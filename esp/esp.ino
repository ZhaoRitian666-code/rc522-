/*
 * ============================================================================
 *  项目：RFID 门锁系统（STM32F103 + ESP32-S3-N16R8）
 *  阶段 3：MQTT 上云
 *
 *  在阶段 1（WiFi + NTP）、阶段 2（STM32↔ESP32 串口）基础上新增：
 *    1. 通过 MQTT 连接公共 broker（broker.emqx.io），免注册免认证
 *    2. 刷卡事件（STM32 的 0x01 帧）→ 发布 JSON 到 rfid_door/card
 *    3. 订阅 rfid_door/cmd，收到 open 命令 → 发远程开门帧给 STM32
 *    4. 保留 USB 串口 `open` 命令（本地测试用）
 *
 *  帧协议（阶段 2）：
 *    | 0xAA | 0x55 | LEN | TYPE | DATA[0..LEN-1] | CHECKSUM |
 *    CHECKSUM = LEN ^ TYPE ^ DATA[0] ^ ... ^ DATA[LEN-1]
 *    TYPE: 0x01=刷卡事件(STM32->ESP32)  0x02=远程开门(ESP32->STM32)  0x81=ACK
 *
 *  接线（阶段 2）：
 *    STM32 PB10 (USART3_TX)  → ESP32 GPIO18 (Serial1 RX)
 *    STM32 PB11 (USART3_RX)  ← ESP32 GPIO17 (Serial1 TX)
 *    GND ↔ GND（必须共地）
 *
 *  测试（阶段 3）：
 *    电脑装 MQTTX（https://mqttx.app）：
 *      订阅 rfid_door/card → 刷卡时实时看到 JSON 记录
 *      向 rfid_door/cmd 发 "open" → 门锁动作（远程开门）
 *
 *  开发板配置（Arduino IDE）：
 *    开发板   : ESP32S3 Dev Module
 *    Flash 大小: 16MB (128Mb)
 *    PSRAM    : OPI PSRAM (Enabled)
 *    需安装库 : PubSubClient（作者 Nick O'Leary）
 * ============================================================================
 */

#include <WiFi.h>
#include <time.h>
#include <PubSubClient.h>

/* ----------------------------- 用户配置区 ----------------------------- */
#define WIFI_SSID      "YOUR_WIFI_SSID"        // 改成你的 WiFi 名称
#define WIFI_PASSWORD  "YOUR_WIFI_PASSWORD"    // 改成你的 WiFi 密码
#define ENABLE_WIFI    1                       // 1=联网+NTP+MQTT；0=只测串口链路
#define PRINT_INTERVAL_MS  5000L               // 时间打印间隔（毫秒）

/* NTP 服务器（按顺序尝试） */
const char* ntpServer1 = "ntp.aliyun.com";     // 阿里云 NTP
const char* ntpServer2 = "ntp.ntsc.ac.cn";     // 国家授时中心
const char* ntpServer3 = "pool.ntp.org";       // 全球 NTP 池

/* 中国时区：UTC+8，无夏令时 */
const long   gmtOffset_sec      = 8 * 3600;
const int    daylightOffset_sec = 0;

/* ------------------------- Stage 2: STM32 串口 ------------------------- */
#define STM32_RX_PIN   18                // Serial1 RX ← STM32 PB10 (USART3_TX)
#define STM32_TX_PIN   17                // Serial1 TX → STM32 PB11 (USART3_RX)
#define STM32_BAUD     115200

/* 帧类型 */
#define TYPE_SWIPE       0x01            // STM32→ESP32 刷卡事件
#define TYPE_REMOTE_OPEN 0x02            // ESP32→STM32 远程开门
#define TYPE_ACK         0x81            // ESP32→STM32 应答

/* ------------------------- Stage 3: MQTT 配置 ------------------------- */
#define MQTT_SERVER      "broker.emqx.io"  // 公共 broker，免注册
#define MQTT_PORT        1883
#define MQTT_USER        "public"
#define MQTT_PASS        "public"
#define TOPIC_CARD       "rfid_door/card"  // 刷卡事件上报主题
#define TOPIC_CMD        "rfid_door/cmd"   // 远程开门命令主题

WiFiClient    espClient;
PubSubClient  mqttClient(espClient);

/* 接收帧解析状态机 */
static uint8_t rcv_state = 0;   /* 0=等AA 1=等55 2=收LEN 3=收TYPE 4=收DATA 5=收CHK */
static uint8_t rcv_len = 0, rcv_idx = 0, rcv_type = 0;
static uint8_t rcv_chk = 0;
static uint8_t rcv_data[16];

/* ----------------------------- 函数声明 ----------------------------- */
void connectWiFi(void);
void syncNTP(void);
void timeString(char *buf, size_t n);
void printTime(void);
void parseSTM32Byte(uint8_t b);
void handleSTM32Frame(uint8_t type, uint8_t *data, uint8_t len);
void sendSTM32Frame(uint8_t type, uint8_t *data, uint8_t len);
void handleSerialCommand(void);
void mqttReconnect(void);
void mqttCallback(char *topic, byte *payload, unsigned int len);

/* ====================================================================
 * setup()
 * ==================================================================== */
void setup() {
  Serial.begin(115200);
  delay(300);

  Serial.println("\r\n========================================");
  Serial.println("  ESP32-S3 Stage 3: MQTT to cloud");
  Serial.println("========================================");

  /* 1. 打印开发板信息，确认 N16R8 配置正确 */
  Serial.printf("Chip Model    : %s\r\n", ESP.getChipModel());
  Serial.printf("Flash Size    : %d MB\r\n", ESP.getFlashChipSize() / (1024 * 1024));
  Serial.printf("PSRAM Size    : %d MB\r\n", ESP.getPsramSize() / (1024 * 1024));
  Serial.printf("MAC Address   : %s\r\n", WiFi.macAddress().c_str());

#if ENABLE_WIFI
  /* 2. 连接 WiFi */
  connectWiFi();

  /* 3. NTP 时间同步 */
  syncNTP();

  /* 4. Stage 3：初始化 MQTT */
  mqttClient.setServer(MQTT_SERVER, MQTT_PORT);
  mqttClient.setCallback(mqttCallback);
  mqttClient.setKeepAlive(30);
  Serial.printf("[MQTT] Server: %s:%d\r\n", MQTT_SERVER, MQTT_PORT);
#else
  Serial.println("[WiFi] DISABLED (ENABLE_WIFI=0), serial link only");
#endif

  /* 5. Stage 2：初始化与 STM32 通信的 UART */
  Serial1.begin(STM32_BAUD, SERIAL_8N1, STM32_RX_PIN, STM32_TX_PIN);
  Serial.printf("[Stage2] Serial1 ready: TX=GPIO%d RX=GPIO%d @%d baud\r\n",
                STM32_TX_PIN, STM32_RX_PIN, STM32_BAUD);
  Serial.println("[Stage2] Waiting for card events...");
}

/* ====================================================================
 * loop()
 * ==================================================================== */
void loop() {
#if ENABLE_WIFI
  /* 断线自动重连（Stage 1/3） */
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WiFi] disconnected, reconnecting...");
    connectWiFi();
  }

  /* MQTT 断线重连 + 收发心跳 */
  if (!mqttClient.connected()) {
    mqttReconnect();
  }
  mqttClient.loop();

  /* Stage 1：周期性打印当前时间（不阻塞，用 millis 判断） */
  static uint32_t lastPrint = 0;
  if (millis() - lastPrint >= PRINT_INTERVAL_MS) {
    lastPrint = millis();
    printTime();
  }
#endif

  /* Stage 2：收 STM32 上报的数据，逐字节喂解析器 */
  while (Serial1.available()) {
    parseSTM32Byte((uint8_t)Serial1.read());
  }

  /* Stage 2：USB 串口监控命令（远程开门本地测试用） */
  handleSerialCommand();
}

/* ====================================================================
 * 连接 WiFi（带超时）
 * ==================================================================== */
void connectWiFi(void) {
  WiFi.mode(WIFI_STA);
  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);

  Serial.printf("[WiFi] Connecting to \"%s\"", WIFI_SSID);

  /* 最多等待 20 秒 */
  uint32_t start = millis();
  while (WiFi.status() != WL_CONNECTED && (millis() - start) < 20000) {
    delay(500);
    Serial.print(".");
  }

  if (WiFi.status() == WL_CONNECTED) {
    Serial.println("\r\n[WiFi] Connected!");
    Serial.printf("[WiFi] IP      : %s\r\n", WiFi.localIP().toString().c_str());
    Serial.printf("[WiFi] Gateway : %s\r\n", WiFi.gatewayIP().toString().c_str());
    Serial.printf("[WiFi] DNS     : %s\r\n", WiFi.dnsIP().toString().c_str());
  } else {
    Serial.println("\r\n[WiFi] Connect FAILED!");
    Serial.println("[WiFi] Please check SSID / password / signal, then reboot.");
    while (1) { delay(1000); }   // 连不上就停在这，便于排查
  }
}

/* ====================================================================
 * NTP 时间同步（带等待）
 * ==================================================================== */
void syncNTP(void) {
  /* 配置三个 NTP 服务器 + 时区偏移 */
  configTime(gmtOffset_sec, daylightOffset_sec, ntpServer1, ntpServer2, ntpServer3);

  Serial.println("[NTP] Waiting for time sync...");

  /* 时间未同步时 time() 返回 1970 年附近的小数值，用此判断是否同步成功 */
  time_t now = time(nullptr);
  uint32_t start = millis();
  while (now < 8 * 3600 && (millis() - start) < 15000) {
    delay(500);
    now = time(nullptr);
  }

  if (now < 8 * 3600) {
    Serial.println("[NTP] Sync FAILED! Check WiFi / NTP servers.");
  } else {
    Serial.println("[NTP] Time synced!");
    printTime();
  }
}

/* ====================================================================
 * 取当前时间字符串（北京时区）
 * ==================================================================== */
void timeString(char *buf, size_t n) {
  time_t   now = time(nullptr);
  struct tm *info = localtime(&now);
  if (info == nullptr) {
    snprintf(buf, n, "N/A");
    return;
  }
  strftime(buf, n, "%Y-%m-%d %H:%M:%S", info);
}

/* ====================================================================
 * 打印当前时间（北京时区）
 * ==================================================================== */
void printTime(void) {
  char buf[32];
  timeString(buf, sizeof(buf));
  Serial.printf("[NTP] %s\r\n", buf);
}

/* ====================================================================
 * Stage 2：逐字节解析 STM32 发来的帧
 * ==================================================================== */
void parseSTM32Byte(uint8_t b) {
  switch (rcv_state) {
  case 0:                       /* 等帧头 AA */
    if (b == 0xAA) rcv_state = 1;
    break;
  case 1:                       /* 等帧头 55 */
    if (b == 0x55) { rcv_state = 2; rcv_chk = 0; }
    else if (b == 0xAA) rcv_state = 1;   /* 连续出现 AA */
    else rcv_state = 0;
    break;
  case 2:                       /* LEN */
    rcv_len = b; rcv_chk = b; rcv_idx = 0; rcv_state = 3;
    break;
  case 3:                       /* TYPE */
    rcv_type = b; rcv_chk ^= b;
    rcv_state = (rcv_len == 0) ? 5 : 4;
    break;
  case 4:                       /* DATA */
    rcv_chk ^= b;
    if (rcv_idx < sizeof(rcv_data)) rcv_data[rcv_idx] = b;
    rcv_idx++;
    if (rcv_idx >= rcv_len) rcv_state = 5;
    break;
  case 5:                       /* CHECKSUM：校验通过则处理 */
    if (b == rcv_chk) {
      handleSTM32Frame(rcv_type, rcv_data, rcv_len);
    }
    rcv_state = 0;
    break;
  default:
    rcv_state = 0;
  }
}

/* ====================================================================
 * Stage 2/3：处理一帧完整的 STM32 消息
 * ==================================================================== */
void handleSTM32Frame(uint8_t type, uint8_t *data, uint8_t len) {
  if (type == TYPE_SWIPE && len >= 5) {
    uint8_t uid[4] = { data[0], data[1], data[2], data[3] };
    uint8_t result = data[4];

    char ts[32];
    timeString(ts, sizeof(ts));
    Serial.printf("[CARD] UID: %02X %02X %02X %02X  Result: %s  Time: %s\r\n",
                  uid[0], uid[1], uid[2], uid[3],
                  result ? "OPEN OK" : "OPEN FAIL", ts);

#if ENABLE_WIFI
    /* Stage 3：发布刷卡事件到 MQTT */
    if (mqttClient.connected()) {
      char payload[128];
      snprintf(payload, sizeof(payload),
               "{\"device\":\"rfid_door\",\"uid\":\"%02X%02X%02X%02X\",\"result\":%d,\"time\":\"%s\"}",
               uid[0], uid[1], uid[2], uid[3], result, ts);
      if (mqttClient.publish(TOPIC_CARD, payload)) {
        Serial.printf("[MQTT] Published: %s\r\n", payload);
      } else {
        Serial.println("[MQTT] Publish FAILED");
      }
    }
#endif

    /* 回 ACK 给 STM32（当前 STM32 只处理 0x02，ACK 留给后续扩展） */
    uint8_t ack[1] = { TYPE_SWIPE };
    sendSTM32Frame(TYPE_ACK, ack, 1);
  } else {
    Serial.printf("[UART] Unknown frame: type=0x%02X len=%d\r\n", type, len);
  }
}

/* ====================================================================
 * Stage 2：向 STM32 发送一帧
 * ==================================================================== */
void sendSTM32Frame(uint8_t type, uint8_t *data, uint8_t len) {
  uint8_t frame[2 + 2 + 16 + 1];
  uint8_t chk;
  if (len > 16) len = 16;
  frame[0] = 0xAA;
  frame[1] = 0x55;
  frame[2] = len;
  frame[3] = type;
  chk = (uint8_t)(len ^ type);
  for (uint8_t i = 0; i < len; i++) {
    frame[4 + i] = data[i];
    chk ^= data[i];
  }
  frame[4 + len] = chk;
  Serial1.write(frame, 4 + len + 1);
  Serial.printf("[UART] -> sent frame type=0x%02X len=%d\r\n", type, len);
}

/* ====================================================================
 * Stage 2：USB 串口监控命令（远程开门测试用）
 * ==================================================================== */
void handleSerialCommand(void) {
  static String cmd = "";

  while (Serial.available()) {
    char c = Serial.read();
    if (c == '\n') {
      cmd.trim();
      if (cmd.length() > 0) {
        if (cmd.equalsIgnoreCase("open")) {
          sendSTM32Frame(TYPE_REMOTE_OPEN, NULL, 0);   /* AA 55 00 02 02 */
          Serial.println("[CMD] Remote open frame sent to STM32!");
        } else {
          Serial.printf("[CMD] Unknown command: \"%s\"  (try: open)\r\n", cmd.c_str());
        }
      }
      cmd = "";
    } else if (c != '\r') {
      cmd += c;
    }
  }
}

/* ====================================================================
 * Stage 3：MQTT 断线重连 + 订阅
 * ==================================================================== */
void mqttReconnect(void) {
  while (!mqttClient.connected()) {
    Serial.print("[MQTT] Connecting to broker... ");
    /* 客户端 ID 加芯片 MAC 后缀，避免公共 broker 上与他人冲突 */
    String clientId = "rfid_door_esp32_" + String((uint32_t)ESP.getEfuseMac(), HEX);

    if (mqttClient.connect(clientId.c_str(), MQTT_USER, MQTT_PASS)) {
      Serial.println("OK!");
      mqttClient.subscribe(TOPIC_CMD);
      Serial.printf("[MQTT] Subscribed: %s\r\n", TOPIC_CMD);
    } else {
      Serial.printf("FAILED (rc=%d), retry in 3s\r\n", mqttClient.state());
      delay(3000);
    }
  }
}

/* ====================================================================
 * Stage 3：MQTT 消息回调（收到远程开门命令）
 *   支持两种负载：纯文本 "open"，或 JSON {"cmd":"open"}
 * ==================================================================== */
void mqttCallback(char *topic, byte *payload, unsigned int len) {
  if (strcmp(topic, TOPIC_CMD) != 0) return;

  String msg;
  for (unsigned int i = 0; i < len; i++) msg += (char)payload[i];
  msg.trim();
  Serial.printf("[MQTT] CMD payload: \"%s\"\r\n", msg.c_str());

  bool open = msg.equalsIgnoreCase("open");
  if (!open && msg.indexOf("\"cmd\"") >= 0) {
    open = msg.indexOf("\"open\"") >= 0;
  }

  if (open) {
    Serial.println("[MQTT] Remote open command received!");
    sendSTM32Frame(TYPE_REMOTE_OPEN, NULL, 0);   /* AA 55 00 02 02 */
  }
}

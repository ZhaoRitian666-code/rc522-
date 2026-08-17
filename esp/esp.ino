/*
 * ============================================================================
 *  项目：RFID 门锁系统（STM32F103 + ESP32-S3-N16R8）
 *  阶段 1：ESP32-S3 环境验证 + WiFi 联网 + NTP 时间同步
 *
 *  功能：
 *    1. 启动时打印开发板信息（芯片型号 / Flash / PSRAM），确认 N16R8 配置正确
 *    2. 连接指定的 WiFi 热点
 *    3. 通过 NTP 同步网络时间（中国时区 UTC+8）
 *    4. 循环打印当前时间（作为后续事件上报的时间戳来源）
 *    5. WiFi 断线自动重连
 *
 *  使用前请修改下面的 WIFI_SSID 和 WIFI_PASSWORD 为你自己的热点。
 *
 *  开发板配置（Arduino IDE）：
 *    开发板   : ESP32S3 Dev Module
 *    Flash 大小: 16MB (128Mb)
 *    PSRAM    : OPI PSRAM (Enabled)
 *    Partition: 默认即可
 *    USB CDC  : 如需同时用串口监控和上传，可按需开启
 * ============================================================================
 */

#include <WiFi.h>
#include <time.h>

/* ----------------------------- 用户配置区 ----------------------------- */
#define WIFI_SSID      "YOUR_WIFI_SSID"        // 改成你的 WiFi 名称
#define WIFI_PASSWORD  "YOUR_WIFI_PASSWORD"    // 改成你的 WiFi 密码
#define PRINT_INTERVAL_MS  5000L               // 时间打印间隔（毫秒）

/* NTP 服务器（按顺序尝试） */
const char* ntpServer1 = "ntp.aliyun.com";     // 阿里云 NTP
const char* ntpServer2 = "ntp.ntsc.ac.cn";     // 国家授时中心
const char* ntpServer3 = "pool.ntp.org";       // 全球 NTP 池

/* 中国时区：UTC+8，无夏令时 */
const long   gmtOffset_sec     = 8 * 3600;
const int    daylightOffset_sec = 0;

/* ----------------------------- 函数声明 ----------------------------- */
void connectWiFi(void);
void syncNTP(void);
void printTime(void);

/* ====================================================================
 * setup()
 * ==================================================================== */
void setup() {
  Serial.begin(115200);
  delay(300);

  Serial.println("\r\n========================================");
  Serial.println("  ESP32-S3 Stage 1: WiFi + NTP");
  Serial.println("========================================");

  /* 1. 打印开发板信息，确认 N16R8 配置正确 */
  Serial.printf("Chip Model    : %s\r\n", ESP.getChipModel());
  Serial.printf("Flash Size    : %d MB\r\n", ESP.getFlashChipSize() / (1024 * 1024));
  Serial.printf("PSRAM Size    : %d MB\r\n", ESP.getPsramSize() / (1024 * 1024));
  Serial.printf("Firmware      : %s (sdk %s)\r\n",
                ESP.getSketchMD5().c_str(), ESP.getSdkVersion());
  Serial.printf("MAC Address   : %s\r\n", WiFi.macAddress().c_str());

  /* 2. 连接 WiFi */
  connectWiFi();

  /* 3. NTP 时间同步 */
  syncNTP();
}

/* ====================================================================
 * loop()
 * ==================================================================== */
void loop() {
  /* 断线自动重连 */
  if (WiFi.status() != WL_CONNECTED) {
    Serial.println("[WiFi] disconnected, reconnecting...");
    connectWiFi();
  }

  printTime();

  delay(PRINT_INTERVAL_MS);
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
 * 打印当前时间（北京时区）
 * ==================================================================== */
void printTime(void) {
  time_t   now = time(nullptr);
  struct tm *info = localtime(&now);

  if (info == nullptr) {
    Serial.println("[NTP] Time not available");
    return;
  }

  char buf[32];
  strftime(buf, sizeof(buf), "%Y-%m-%d %H:%M:%S", info);
  Serial.printf("[NTP] %s\r\n", buf);
}

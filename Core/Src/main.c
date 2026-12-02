/* USER CODE BEGIN Header */
/**
  ******************************************************************************
  * @file           : main.c
  * @brief          : Main program body
  ******************************************************************************
  * @attention
  *
  * <h2><center>&copy; Copyright (c) 2021 STMicroelectronics.
  * All rights reserved.</center></h2>
  *
  * This software component is licensed by ST under BSD 3-Clause license,
  * the "License"; You may not use this file except in compliance with the
  * License. You may obtain a copy of the License at:
  *                        opensource.org/licenses/BSD-3-Clause
  *
  ******************************************************************************
  */
/* USER CODE END Header */
/* Includes ------------------------------------------------------------------*/
#include<stdio.h>
#include "main.h"
#include "spi.h"
#include "tim.h"
#include "usart.h"
#include "gpio.h"
#include "rc522.h"
/* Private includes ----------------------------------------------------------*/
/* USER CODE BEGIN Includes */
#include "OLED.h"
#include "i2c.h"
#include "sht30.h"
#include "pca9555_port.h"
/* USER CODE END Includes */

/* Private typedef -----------------------------------------------------------*/
/* USER CODE BEGIN PTD */

/* USER CODE END PTD */

/* Private define ------------------------------------------------------------*/
/* USER CODE BEGIN PD */
// 定义控制引脚
#define LOCK_CTRL_PORT    GPIOA
#define LOCK_CTRL_PIN     GPIO_PIN_3
#define LOCK_FEEDBACK_PORT GPIOB
#define LOCK_FEEDBACK_PIN  GPIO_PIN_1

// 开门时长（毫秒）
#define DOOR_OPEN_TIME  3000

// 读取锁状态（1=开锁/断开，0=上锁/闭合）
#define IS_LOCK_CLOSED()  (HAL_GPIO_ReadPin(LOCK_FEEDBACK_PORT, LOCK_FEEDBACK_PIN) == GPIO_PIN_RESET)

/* PCA9555 LED 测试：
   1 = P0.0~P0.7 设为输出，做二进制计数（低电平点亮）
   0 = P0/P1 全部输入，串口打印输入口数值 */
#define ENABLE_PCA_LED_TEST   1
/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */
uint8_t Usart_Flag;
SHT30_HandleTypeDef sht30;              /* SHT30 句柄 */
PCA9555_PortTypeDef pca9555;            /* PCA9555 句柄 */
/* USER CODE END PV */

/* Private function prototypes -----------------------------------------------*/
void SystemClock_Config(void);
void OpenDoor(void);
/* USER CODE BEGIN PFP */

/* USER CODE END PFP */

/* Private user code ---------------------------------------------------------*/
/* USER CODE BEGIN 0 */
unsigned char aRxBu[1];
unsigned char aTxBu[1]={0x01};
unsigned char URxbuf[7];

int fputc(int ch, FILE *f)	
{
  HAL_UART_Transmit(&huart1, (uint8_t *)&ch, 1, 0xFFFF);
  return ch;
}
/* ================== Stage 2: USART3 与 ESP32 通信 ================== */
/* 帧协议：AA 55 LEN TYPE DATA[0..LEN-1] CHECKSUM
 * TYPE: 0x01=刷卡事件(STM32->ESP32) 0x02=远程开门(ESP32->STM32) 0x81=ACK(ESP32->STM32)
 * CHECKSUM = LEN ^ TYPE ^ DATA[0] ^ ... ^ DATA[LEN-1]
 */
#define TYPE_SWIPE        0x01
#define TYPE_REMOTE_OPEN  0x02

uint8_t rx3_byte;                          /* USART3 单字节接收缓冲 */
volatile uint8_t remote_open_flag = 0;     /* 收到远程开门指令标志（中断里置1） */

/* USART3 接收帧解析状态机 */
static uint8_t rcv_state = 0;   /* 0=等AA 1=等55 2=收LEN 3=收TYPE 4=收DATA 5=收CHK */
static uint8_t rcv_len, rcv_idx, rcv_type;
static uint8_t rcv_chk;
static uint8_t rcv_data[16];

/* 逐字节解析 USART3 收到的数据 */
static void UART3_ParseByte(uint8_t b)
{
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
            if (rcv_type == TYPE_REMOTE_OPEN) remote_open_flag = 1;
        }
        rcv_state = 0;
        break;
    default:
        rcv_state = 0;
    }
}

/* 通过 USART3 发送一帧 */
static void UART3_SendFrame(uint8_t type, uint8_t *data, uint8_t len)
{
    uint8_t frame[2 + 2 + 16 + 1];   /* 头2 + LEN + TYPE + 数据(≤16) + 校验 */
    uint8_t chk, i;
    if (len > 16) len = 16;
    frame[0] = 0xAA;
    frame[1] = 0x55;
    frame[2] = len;
    frame[3] = type;
    chk = (uint8_t)(len ^ type);
    for (i = 0; i < len; i++) {
        frame[4 + i] = data[i];
        chk ^= data[i];
    }
    frame[4 + len] = chk;
    HAL_UART_Transmit(&huart3, frame, 4 + len + 1, 100);
}
/* ============================================================= */
/* USER CODE END 0 */

/**
  * @brief  The application entry point.
  * @retval int
  */
int main(void)
{
  /* USER CODE BEGIN 1 */
  uint8_t RxBuffer[4];
  /* USER CODE END 1 */

  /* MCU Configuration--------------------------------------------------------*/

  /* Reset of all peripherals, Initializes the Flash interface and the Systick. */
  HAL_Init();

  /* USER CODE BEGIN Init */

  /* USER CODE END Init */

  /* Configure the system clock */
  SystemClock_Config();

  /* USER CODE BEGIN SysInit */

  /* USER CODE END SysInit */

  /* Initialize all configured peripherals */
  MX_GPIO_Init();
  MX_TIM2_Init();
//  MX_TIM3_Init();
  MX_USART1_UART_Init();
  MX_USART3_UART_Init();
  MX_SPI2_Init();
  /* USER CODE BEGIN 2 */

  /* I2C1：PB6/PB7，100 kHz，总线上挂 SHT30 与 PCA9555 */
  MX_I2C1_Init();
  SHT30_Init(&sht30, &hi2c1, SHT30_ADDR_GND);
  printf("SHT30 probe: %s\r\n", SHT30_StatusString(SHT30_Probe(&sht30)));
  SHT30_SoftReset(&sht30);

  /* PCA9555：地址 0x20，16 个引脚先全部设为输入，避免上电时误驱动外部电路 */
  if (PCA_PortInit(&pca9555, &hi2c1, PCA9555_ADD_20) == HAL_OK)
  {
    printf("PCA9555 probe: OK\r\n");
#if ENABLE_PCA_LED_TEST
    /* 方向寄存器：0=输出，1=输入。0xFF00 = P0 低 8 位输出，P1 高 8 位输入。
       输出先写全 1，LED 全灭（低电平点亮）。 */
    if ((PCA_PortSetDirection(&pca9555, 0xFF00U) != HAL_OK) ||
        (PCA_PortWriteAll(&pca9555, 0xFFFFU) != HAL_OK))
    {
      printf("PCA9555 LED config: FAIL\r\n");
    }
    else
    {
      printf("PCA9555 LED test: P0.0-P0.7\r\n");
    }
#else
    if (PCA_PortAllInputs(&pca9555) != HAL_OK)
    {
      printf("PCA9555 config: FAIL\r\n");
    }
#endif
  }
  else
  {
    printf("PCA9555 probe: FAIL\r\n");
  }

  OLED_Init();                                    // 初始化 OLED
  OLED_ShowString(1, 2, "RFID Door Lock");        // 第1行固定标题
  OLED_ShowString(2, 1, "Please Scan Card");      // 第2行固定提示
  OLED_ShowString(3, 1, "UID: --------");         // 第3行 UID 占位符
  OLED_ShowString(4, 1, "Status: wait");          // 第4行等待状态

  HAL_UART_Receive_IT(&huart3, &rx3_byte, 1);     // 启动 USART3 接收（远程开门指令）
  /* USER CODE END 2 */

  /* Infinite loop */
  /* USER CODE BEGIN WHILE */
	
	  MFRC_Init();//  ʼ  
    PCD_Reset();//      λ
	
	uint8_t version;
version = MFRC_ReadReg(0x37);  // 读取版本寄存器
printf("RC522 Version: 0x%02X\r\n", version);
   
  while (1)
{
    uint8_t card_id[4];

    /* ---------------- SHT30 单模块测试（非阻塞） ----------------
       每轮 Poll 一次，返回 OK 时温度湿度已通过 CRC 校验。
       每 2 秒发起一次单次测量，不占用总线常驻。 */
    if (SHT30_Poll(&sht30) == SHT30_OK)
    {
        int32_t t100 = (int32_t)(sht30.temperature * 100.0f +
                                 (sht30.temperature >= 0.0f ? 0.5f : -0.5f));
        int32_t h100 = (int32_t)(sht30.humidity * 100.0f + 0.5f);
        int32_t ta   = (t100 < 0) ? -t100 : t100;

        printf("SHT30: %s%d.%02d C, %d.%02d %%RH\r\n",
               (t100 < 0) ? "-" : "",
               (int)(ta / 100), (int)(ta % 100),
               (int)(h100 / 100), (int)(h100 % 100));
    }
    {
        static uint32_t sht_tick = 0;
        if ((HAL_GetTick() - sht_tick) >= 2000U)
        {
            sht_tick = HAL_GetTick();
            (void)SHT30_StartMeasurement(&sht30);
        }
    }

#if ENABLE_PCA_LED_TEST
    /* ---------------- PCA9555 LED 测试 ----------------
       P0.0~P0.7 每 120 ms 递增一次二进制数，低电平点亮。
       P0.0 是最低位；bit=0 亮，bit=1 灭。 */
    {
        static uint32_t led_tick = 0;
        static uint8_t  led_count = 0;

        if ((HAL_GetTick() - led_tick) >= 120U)
        {
            led_tick = HAL_GetTick();
            if (pca9555.ready)
            {
                (void)PCA_PortWriteAll(&pca9555,
                                       (uint16_t)(0xFF00U | (uint16_t)(uint8_t)(~led_count)));
            }
            led_count++;
        }
    }
#else
    /* ---------------- PCA9555 输入测试（与 SHT30 交替访问） ----------------
       16 个引脚全部为输入；读回值 bit0~7 = Port0，bit8~15 = Port1。 */
    {
        static uint32_t pca_tick = 0;
        if ((HAL_GetTick() - pca_tick) >= 1500U)
        {
            uint16_t inputs = 0;
            pca_tick = HAL_GetTick();
            if (pca9555.ready && (PCA_PortReadAll(&pca9555, &inputs) == HAL_OK))
            {
                printf("PCA9555 IN: 0x%04X\r\n", inputs);
            }
            else
            {
                printf("PCA9555 IN: read fail\r\n");
            }
        }
    }
#endif

    /* 处理 ESP32 远程开门指令（USART3 中断解析置位标志） */
    if (remote_open_flag) {
        remote_open_flag = 0;
        printf("Remote open command.\r\n");
        OLED_ShowString(4, 9, "open");
        OpenDoor();
        OLED_ShowString(4, 9, "wait");
        /* 继电器已干扰 RC522：开门后立即复位，避免下次寻卡卡死 */
        PCD_Reset();
        HAL_Delay(50);
        PCD_Halt();
    }

    uint8_t req_status = PCD_Request(PICC_REQIDL, RxBuffer);
    printf("Req: %d\r\n", req_status);   // 打印返回值

    if(req_status == PCD_OK) {
        HAL_Delay(5);
        if(PCD_Anticoll(card_id) == PCD_OK) {
            printf("Card UID: %02X %02X %02X %02X\r\n",
                   card_id[0], card_id[1], card_id[2], card_id[3]);

            // 第3行显示卡号 UID（8位十六进制）
            uint32_t uid = ((uint32_t)card_id[0] << 24) | ((uint32_t)card_id[1] << 16)
                          | ((uint32_t)card_id[2] << 8) | card_id[3];
            OLED_ShowHexNum(3, 6, uid, 8);

            // 第4行显示开门状态
            OLED_ShowString(4, 9, "open");
            OpenDoor();
            OLED_ShowString(4, 9, "wait");

            // Stage 2: 上报刷卡事件给 ESP32（UID 4字节 + 开门结果 1=成功）
            uint8_t evt[5] = { card_id[0], card_id[1], card_id[2], card_id[3], 1 };
            UART3_SendFrame(TYPE_SWIPE, evt, 5);

            // 继电器动作大概率已把 RC522 干扰死：开门后立即重新初始化芯片，
            // 这样下一次寻卡不会经历 5 秒卡死（相比等 PCD_ERR 才恢复，这里提前复位）
            PCD_Reset();
            HAL_Delay(50);          // 等卡片在 RF 场重启后重新上电
            PCD_Halt();             // 让卡片休眠，避免卡片一直放在感应区时重复开门
        }
    } else if (req_status == PCD_ERR) {
        // RC522 通信错误（254）：芯片已卡死，重新初始化恢复
        PCD_Reset();
    }
    HAL_Delay(500);
}
}

/**
  * @brief System Clock Configuration
  * @retval None
  */
void SystemClock_Config(void)
{
  RCC_OscInitTypeDef RCC_OscInitStruct = {0};
  RCC_ClkInitTypeDef RCC_ClkInitStruct = {0};

  /** Initializes the RCC Oscillators according to the specified parameters
  * in the RCC_OscInitTypeDef structure.
  */
  RCC_OscInitStruct.OscillatorType = RCC_OSCILLATORTYPE_HSE;
  RCC_OscInitStruct.HSEState = RCC_HSE_ON;
  RCC_OscInitStruct.HSEPredivValue = RCC_HSE_PREDIV_DIV1;
  RCC_OscInitStruct.HSIState = RCC_HSI_ON;
  RCC_OscInitStruct.PLL.PLLState = RCC_PLL_ON;
  RCC_OscInitStruct.PLL.PLLSource = RCC_PLLSOURCE_HSE;
  RCC_OscInitStruct.PLL.PLLMUL = RCC_PLL_MUL9;
  if (HAL_RCC_OscConfig(&RCC_OscInitStruct) != HAL_OK)
  {
    Error_Handler();
  }
  /** Initializes the CPU, AHB and APB buses clocks
  */
  RCC_ClkInitStruct.ClockType = RCC_CLOCKTYPE_HCLK|RCC_CLOCKTYPE_SYSCLK
                              |RCC_CLOCKTYPE_PCLK1|RCC_CLOCKTYPE_PCLK2;
  RCC_ClkInitStruct.SYSCLKSource = RCC_SYSCLKSOURCE_PLLCLK;
  RCC_ClkInitStruct.AHBCLKDivider = RCC_SYSCLK_DIV1;
  RCC_ClkInitStruct.APB1CLKDivider = RCC_HCLK_DIV2;
  RCC_ClkInitStruct.APB2CLKDivider = RCC_HCLK_DIV1;

  if (HAL_RCC_ClockConfig(&RCC_ClkInitStruct, FLASH_LATENCY_2) != HAL_OK)
  {
    Error_Handler();
  }
}

/* USER CODE BEGIN 4 */
void		HAL_TIM_PeriodElapsedCallback(TIM_HandleTypeDef *htim){
				static unsigned char a;
				if(htim->Instance==TIM2){
//					__HAL_TIM_SET_COMPARE(&htim3,TIM_CHANNEL_2,a);
					TIM3->CCR2=a;
					if(a>=20)a=0;
					a++;

				}
}
//void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart){
//	if(huart->Instance == USART1){
//		HAL_UART_Receive_IT(&huart1,aRxBu,1);
//		HAL_UART_Transmit(&huart1,aRxBu,sizeof(aRxBu),100);
//		
//	}
//}
void HAL_UART_RxCpltCallback(UART_HandleTypeDef *huart)
{
		static uint8_t count,last_data,last_last_data;
    if(huart->Instance == USART1){

				 if(Usart_Flag==0)
					{	
							if(last_data==(char)'t' &&last_last_data==(char)'s') 
							Usart_Flag=1,count=0;	
					}
				 if(Usart_Flag==1)
					{	
							URxbuf[count]=aRxBu[0];     
							count++;                
							if(count==7){Usart_Flag=0;	HAL_UART_Transmit(&huart1,URxbuf,sizeof(URxbuf),100);}			
					}
					last_last_data=last_data;
					last_data=aRxBu[0];
					HAL_UART_Transmit(&huart1,URxbuf,sizeof(URxbuf),100);
		      HAL_UART_Receive_IT(&huart1,aRxBu,1);
			}
    else if(huart->Instance == USART3) {
        UART3_ParseByte(rx3_byte);                  /* 解析远程开门帧 */
        HAL_UART_Receive_IT(&huart3, &rx3_byte, 1); /* 继续接收 */
    }
}


/* USER CODE END 4 */


/* USER CODE BEGIN 5 */
void OpenDoor(void) {
//    if(IS_LOCK_CLOSED() == 0) {
//        // 锁已经是打开状态，不用重复开
//        printf("Door already open.\r\n");
//        return;
//    }
//    
//    // 给继电器高电平，开锁（假设继电器高电平触发）
//    HAL_GPIO_WritePin(LOCK_CTRL_PORT, LOCK_CTRL_PIN, GPIO_PIN_SET);
//    printf("Opening door...\r\n");
//    
//    // 等待反馈线真正断开（即开锁完成）
//    uint32_t timeout = 2000; // 最多等2秒
//    while(timeout--) {
//        if(IS_LOCK_CLOSED() == 0) break;
//        HAL_Delay(1);
//    }
//    
//    // 保持开门状态一段时间
//    HAL_Delay(DOOR_OPEN_TIME);
//    
//    // 关锁
//    HAL_GPIO_WritePin(LOCK_CTRL_PORT, LOCK_CTRL_PIN, GPIO_PIN_RESET);
//    printf("Door closed.\r\n");



    // 忽略反馈，强制开锁
    printf("Opening door...\r\n");
    HAL_GPIO_WritePin(LOCK_CTRL_PORT, LOCK_CTRL_PIN, GPIO_PIN_SET);
    HAL_Delay(DOOR_OPEN_TIME);
    HAL_GPIO_WritePin(LOCK_CTRL_PORT, LOCK_CTRL_PIN, GPIO_PIN_RESET);
    printf("Door closed.\r\n");
}

/* USER CODE END 5 */


/**
  * @brief  This function is executed in case of error occurrence.
  * @retval None
  */
void Error_Handler(void)
{
  /* USER CODE BEGIN Error_Handler_Debug */
  /* User can add his own implementation to report the HAL error return state */
  __disable_irq();
	printf("error\r\n");
  while (1)
  {
  }
  /* USER CODE END Error_Handler_Debug */
}

#ifdef  USE_FULL_ASSERT
/**
  * @brief  Reports the name of the source file and the source line number
  *         where the assert_param error has occurred.
  * @param  file: pointer to the source file name
  * @param  line: assert_param error line source number
  * @retval None
  */
void assert_failed(uint8_t *file, uint32_t line)
{
  /* USER CODE BEGIN 6 */
  /* User can add his own implementation to report the file name and line number,
     ex: printf("Wrong parameters value: file %s on line %d\r\n", file, line) */
  /* USER CODE END 6 */
}
#endif /* USE_FULL_ASSERT */

/************************ (C) COPYRIGHT STMicroelectronics *****END OF FILE****/
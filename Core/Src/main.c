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
/* USER CODE END PD */

/* Private macro -------------------------------------------------------------*/
/* USER CODE BEGIN PM */

/* USER CODE END PM */

/* Private variables ---------------------------------------------------------*/

/* USER CODE BEGIN PV */
uint8_t Usart_Flag;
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
	
  OLED_Init();                                    // 初始化 OLED
  OLED_ShowString(1, 2, "RFID Door Lock");        // 第1行固定标题
  OLED_ShowString(2, 1, "Please Scan Card");      // 第2行固定提示
  OLED_ShowString(3, 1, "UID: --------");         // 第3行 UID 占位符
  OLED_ShowString(4, 1, "Status: wait");          // 第4行等待状态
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
#include "main.h"          // 包含 HAL 库头文件
#include "OLED_Font.h"

/* 引脚定义（使用 HAL 库宏） */
#define OLED_W_SCL(x)   HAL_GPIO_WritePin(GPIOB, GPIO_PIN_8, (x) ? GPIO_PIN_SET : GPIO_PIN_RESET)
#define OLED_W_SDA(x)   HAL_GPIO_WritePin(GPIOB, GPIO_PIN_9, (x) ? GPIO_PIN_SET : GPIO_PIN_RESET)

/**
  * @brief  初始化 I2C 引脚（开漏输出）
  */
void OLED_I2C_Init(void)
{
    __HAL_RCC_GPIOB_CLK_ENABLE();

    GPIO_InitTypeDef GPIO_InitStruct = {0};
    GPIO_InitStruct.Pin = GPIO_PIN_8 | GPIO_PIN_9;
    GPIO_InitStruct.Mode = GPIO_MODE_OUTPUT_OD;
    GPIO_InitStruct.Pull = GPIO_PULLUP;
    GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_HIGH;
    HAL_GPIO_Init(GPIOB, &GPIO_InitStruct);

    OLED_W_SCL(1);
    OLED_W_SDA(1);
}

/**
  * @brief  I2C 起始信号
  */
void OLED_I2C_Start(void)
{
    OLED_W_SDA(1);
    OLED_W_SCL(1);
    OLED_W_SDA(0);
    OLED_W_SCL(0);
}

/**
  * @brief  I2C 停止信号
  */
void OLED_I2C_Stop(void)
{
    OLED_W_SDA(0);
    OLED_W_SCL(1);
    OLED_W_SDA(1);
}

/**
  * @brief  I2C 发送一个字节（不检查应答）
  * @param  Byte 要发送的数据
  */
void OLED_I2C_SendByte(uint8_t Byte)
{
    for (uint8_t i = 0; i < 8; i++)
    {
        OLED_W_SDA((Byte & (0x80 >> i)) ? 1 : 0);
        OLED_W_SCL(1);
        OLED_W_SCL(0);
    }
    OLED_W_SCL(1);   // 额外时钟，忽略应答
    OLED_W_SCL(0);
}

/**
  * @brief  写命令
  */
void OLED_WriteCommand(uint8_t Command)
{
    OLED_I2C_Start();
    OLED_I2C_SendByte(0x78);      // 从机地址（默认 0x78）
    OLED_I2C_SendByte(0x00);      // 控制字节：写命令
    OLED_I2C_SendByte(Command);
    OLED_I2C_Stop();
}

/**
  * @brief  写数据
  */
void OLED_WriteData(uint8_t Data)
{
    OLED_I2C_Start();
    OLED_I2C_SendByte(0x78);      // 从机地址
    OLED_I2C_SendByte(0x40);      // 控制字节：写数据
    OLED_I2C_SendByte(Data);
    OLED_I2C_Stop();
}

/**
  * @brief  设置光标位置
  * @param  Y 页地址（0~7）
  * @param  X 列地址（0~127）
  */
void OLED_SetCursor(uint8_t Y, uint8_t X)
{
    OLED_WriteCommand(0xB0 | Y);
    OLED_WriteCommand(0x10 | ((X & 0xF0) >> 4));
    OLED_WriteCommand(0x00 | (X & 0x0F));
}

/**
  * @brief  清屏（全黑）
  */
void OLED_Clear(void)
{
    for (uint8_t j = 0; j < 8; j++)
    {
        OLED_SetCursor(j, 0);
        for (uint8_t i = 0; i < 128; i++)
        {
            OLED_WriteData(0x00);
        }
    }
}

/**
  * @brief  显示一个字符（8×16 点阵）
  * @param  Line  行号（1~4）
  * @param  Column 列号（1~16）
  * @param  Char  ASCII 字符
  */
void OLED_ShowChar(uint8_t Line, uint8_t Column, char Char)
{
    uint8_t i;
    OLED_SetCursor((Line - 1) * 2, (Column - 1) * 8);
    for (i = 0; i < 8; i++)
    {
        OLED_WriteData(OLED_F8x16[Char - ' '][i]);
    }
    OLED_SetCursor((Line - 1) * 2 + 1, (Column - 1) * 8);
    for (i = 0; i < 8; i++)
    {
        OLED_WriteData(OLED_F8x16[Char - ' '][i + 8]);
    }
}

/**
  * @brief  显示字符串
  */
void OLED_ShowString(uint8_t Line, uint8_t Column, char *String)
{
    for (uint8_t i = 0; String[i] != '\0'; i++)
    {
        OLED_ShowChar(Line, Column + i, String[i]);
    }
}

/**
  * @brief  计算 X 的 Y 次方（辅助函数）
  */
uint32_t OLED_Pow(uint32_t X, uint32_t Y)
{
    uint32_t Result = 1;
    while (Y--)
    {
        Result *= X;
    }
    return Result;
}

/**
  * @brief  显示十进制数字（无符号）
  */
void OLED_ShowNum(uint8_t Line, uint8_t Column, uint32_t Number, uint8_t Length)
{
    for (uint8_t i = 0; i < Length; i++)
    {
        OLED_ShowChar(Line, Column + i, Number / OLED_Pow(10, Length - i - 1) % 10 + '0');
    }
}

/**
  * @brief  显示十进制数字（有符号）
  */
void OLED_ShowSignedNum(uint8_t Line, uint8_t Column, int32_t Number, uint8_t Length)
{
    uint32_t Number1;
    if (Number >= 0)
    {
        OLED_ShowChar(Line, Column, '+');
        Number1 = Number;
    }
    else
    {
        OLED_ShowChar(Line, Column, '-');
        Number1 = -Number;
    }
    for (uint8_t i = 0; i < Length; i++)
    {
        OLED_ShowChar(Line, Column + i + 1, Number1 / OLED_Pow(10, Length - i - 1) % 10 + '0');
    }
}

/**
  * @brief  显示十六进制数字
  */
void OLED_ShowHexNum(uint8_t Line, uint8_t Column, uint32_t Number, uint8_t Length)
{
    for (uint8_t i = 0; i < Length; i++)
    {
        uint8_t SingleNumber = Number / OLED_Pow(16, Length - i - 1) % 16;
        if (SingleNumber < 10)
            OLED_ShowChar(Line, Column + i, SingleNumber + '0');
        else
            OLED_ShowChar(Line, Column + i, SingleNumber - 10 + 'A');
    }
}

/**
  * @brief  显示二进制数字
  */
void OLED_ShowBinNum(uint8_t Line, uint8_t Column, uint32_t Number, uint8_t Length)
{
    for (uint8_t i = 0; i < Length; i++)
    {
        OLED_ShowChar(Line, Column + i, Number / OLED_Pow(2, Length - i - 1) % 2 + '0');
    }
}

/**
  * @brief  OLED 初始化（含上电延时）
  */
void OLED_Init(void)
{
    // 上电延时（用 HAL_Delay 或软件延时）
    HAL_Delay(100);   // 若没有 HAL_Delay，可用循环代替

    OLED_I2C_Init();

    OLED_WriteCommand(0xAE);   // 关闭显示

    OLED_WriteCommand(0xD5);   // 设置时钟分频
    OLED_WriteCommand(0x80);

    OLED_WriteCommand(0xA8);   // 设置多路复用
    OLED_WriteCommand(0x3F);

    OLED_WriteCommand(0xD3);   // 设置显示偏移
    OLED_WriteCommand(0x00);

    OLED_WriteCommand(0x40);   // 设置显示开始行

    OLED_WriteCommand(0xA1);   // 段重映射（正常）
    OLED_WriteCommand(0xC8);   // 扫描方向（正常）

    OLED_WriteCommand(0xDA);   // COM 引脚硬件配置
    OLED_WriteCommand(0x12);

    OLED_WriteCommand(0x81);   // 设置对比度
    OLED_WriteCommand(0xCF);

    OLED_WriteCommand(0xD9);   // 预充电周期
    OLED_WriteCommand(0xF1);

    OLED_WriteCommand(0xDB);   // VCOM 取消选择级别
    OLED_WriteCommand(0x30);

    OLED_WriteCommand(0xA4);   // 全部像素开启

    OLED_WriteCommand(0xA6);   // 正常显示（非反显）

    OLED_WriteCommand(0x8D);   // 开启充电泵
    OLED_WriteCommand(0x14);

    OLED_WriteCommand(0xAF);   // 开启显示

    OLED_Clear();              // 清屏
}
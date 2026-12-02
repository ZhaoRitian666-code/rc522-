/**
  ******************************************************************************
  * @file    i2c.h
  * @brief   I2C1 初始化（PB6=SCL / PB7=SDA，100 kHz）
  *
  * 说明：本工程未用 CubeMX 勾选 I2C1，这里手写初始化，
  *       避免重新生成代码时影响已有的读卡、OLED、串口逻辑。
  ******************************************************************************
  */
#ifndef __I2C_H__
#define __I2C_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"

extern I2C_HandleTypeDef hi2c1;

void MX_I2C1_Init(void);

#ifdef __cplusplus
}
#endif

#endif /* __I2C_H__ */

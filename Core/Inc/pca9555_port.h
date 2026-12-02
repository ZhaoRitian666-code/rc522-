/**
  ******************************************************************************
  * @file    pca9555_port.h
  * @brief   PCA9555 适配层：在克隆驱动外面加总线互斥与状态记录
  *
  * 底层仍使用 PCA9555_STM32/pca9555.c 的 API，不重写寄存器时序。
  * 每个公开函数在调用前后成对获取/释放 I2C1 总线。
  ******************************************************************************
  */
#ifndef __PCA9555_PORT_H__
#define __PCA9555_PORT_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"
#include "pca9555.h"

typedef struct
{
  PCA9555_HandleTypeDef dev;
  uint8_t               ready;      /* 1=探测成功 */
  uint32_t              err_count;
} PCA9555_PortTypeDef;

/* 初始化并探测；失败不阻塞启动 */
HAL_StatusTypeDef PCA_PortInit(PCA9555_PortTypeDef *port, I2C_HandleTypeDef *hi2c, uint8_t addr7);

/* 16 个引脚全部设为输入（正常极性） */
HAL_StatusTypeDef PCA_PortAllInputs(PCA9555_PortTypeDef *port);

HAL_StatusTypeDef PCA_PortPinMode(PCA9555_PortTypeDef *port, uint8_t pin,
                                  PCA9555_PinMode_t mode);

HAL_StatusTypeDef PCA_PortWrite(PCA9555_PortTypeDef *port, uint8_t pin, uint8_t level);

HAL_StatusTypeDef PCA_PortRead(PCA9555_PortTypeDef *port, uint8_t pin, uint8_t *level);

/* 一次读回 16 位输入口：bit0~7 = Port0，bit8~15 = Port1 */
HAL_StatusTypeDef PCA_PortReadAll(PCA9555_PortTypeDef *port, uint16_t *value);

/* 一次写 16 位方向寄存器：0=输出，1=输入 */
HAL_StatusTypeDef PCA_PortSetDirection(PCA9555_PortTypeDef *port, uint16_t config);

/* 一次写 16 位输出锁存器：bit0~7 = Port0，bit8~15 = Port1 */
HAL_StatusTypeDef PCA_PortWriteAll(PCA9555_PortTypeDef *port, uint16_t value);

#ifdef __cplusplus
}
#endif

#endif /* __PCA9555_PORT_H__ */

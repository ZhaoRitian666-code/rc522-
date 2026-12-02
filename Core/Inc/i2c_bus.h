/**
  ******************************************************************************
  * @file    i2c_bus.h
  * @brief   I2C1 总线互斥（SHT30 与 PCA9555 分时使用）
  *
  * 本工程为裸机单线程，I2C 只在主循环上下文访问；这里仍加一层显式锁，
  * 目的是：1) 防止以后把某个访问放进中断；2) 让“谁在用总线”可查。
  ******************************************************************************
  */
#ifndef __I2C_BUS_H__
#define __I2C_BUS_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"

typedef enum
{
  I2C_OWNER_NONE = 0,
  I2C_OWNER_SHT30,
  I2C_OWNER_PCA9555,
  I2C_OWNER_OTHER
} I2C_Owner;

/* 获取总线：成功返回 HAL_OK；超时返回 HAL_TIMEOUT；重入返回 HAL_BUSY */
HAL_StatusTypeDef I2C_BusAcquire(I2C_Owner owner, uint32_t timeout_ms);

/* 释放总线：只有持有者才能释放 */
void I2C_BusRelease(I2C_Owner owner);

I2C_Owner I2C_BusOwner(void);

#ifdef __cplusplus
}
#endif

#endif /* __I2C_BUS_H__ */

/**
  ******************************************************************************
  * @file    i2c_bus.c
  * @brief   I2C1 总线互斥实现
  ******************************************************************************
  */
#include "i2c_bus.h"

static volatile I2C_Owner s_owner = I2C_OWNER_NONE;

HAL_StatusTypeDef I2C_BusAcquire(I2C_Owner owner, uint32_t timeout_ms)
{
  uint32_t start;

  if (owner == I2C_OWNER_NONE)
  {
    return HAL_ERROR;
  }
  if (s_owner == owner)
  {
    return HAL_BUSY;                 /* 同一驱动重入，视为错误 */
  }

  start = HAL_GetTick();
  while (s_owner != I2C_OWNER_NONE)
  {
    if ((HAL_GetTick() - start) >= timeout_ms)
    {
      return HAL_TIMEOUT;
    }
  }

  s_owner = owner;
  return HAL_OK;
}

void I2C_BusRelease(I2C_Owner owner)
{
  if (s_owner == owner)
  {
    s_owner = I2C_OWNER_NONE;
  }
}

I2C_Owner I2C_BusOwner(void)
{
  return s_owner;
}

/**
  ******************************************************************************
  * @file    pca9555_port.c
  * @brief   PCA9555 适配层实现
  ******************************************************************************
  */
#include "pca9555_port.h"
#include "i2c_bus.h"

#define PCA_BUS_TIMEOUT_MS   5U

static HAL_StatusTypeDef pca_lock(void)
{
  return I2C_BusAcquire(I2C_OWNER_PCA9555, PCA_BUS_TIMEOUT_MS);
}

static void pca_unlock(void)
{
  I2C_BusRelease(I2C_OWNER_PCA9555);
}

HAL_StatusTypeDef PCA_PortInit(PCA9555_PortTypeDef *port, I2C_HandleTypeDef *hi2c, uint8_t addr7)
{
  HAL_StatusTypeDef status;

  if (port == NULL || hi2c == NULL)
  {
    return HAL_ERROR;
  }

  port->ready     = 0;
  port->err_count = 0;

  if (pca_lock() != HAL_OK)
  {
    return HAL_BUSY;
  }
  status = pca9555_init(&port->dev, hi2c, addr7);
  pca_unlock();

  if (status == HAL_OK)
  {
    port->ready = 1;
  }
  else
  {
    port->err_count++;
  }
  return status;
}

HAL_StatusTypeDef PCA_PortAllInputs(PCA9555_PortTypeDef *port)
{
  HAL_StatusTypeDef status = HAL_OK;
  uint8_t pin;

  if (port == NULL || !port->ready)
  {
    return HAL_ERROR;
  }
  if (pca_lock() != HAL_OK)
  {
    return HAL_BUSY;
  }

  for (pin = 0; pin < 16U; pin++)
  {
    status = pca9555_pinMode(&port->dev, pin, PCA9555_PIN_INPUT_MODE,
                             PCA9555_POLARITY_NORMAL);
    if (status != HAL_OK)
    {
      break;
    }
  }

  pca_unlock();
  if (status != HAL_OK)
  {
    port->err_count++;
  }
  return status;
}

HAL_StatusTypeDef PCA_PortPinMode(PCA9555_PortTypeDef *port, uint8_t pin,
                                  PCA9555_PinMode_t mode)
{
  HAL_StatusTypeDef status;

  if (port == NULL || !port->ready || pin > 15U)
  {
    return HAL_ERROR;
  }
  if (pca_lock() != HAL_OK)
  {
    return HAL_BUSY;
  }
  status = pca9555_pinMode(&port->dev, pin, mode, PCA9555_POLARITY_NORMAL);
  pca_unlock();

  if (status != HAL_OK)
  {
    port->err_count++;
  }
  return status;
}

HAL_StatusTypeDef PCA_PortWrite(PCA9555_PortTypeDef *port, uint8_t pin, uint8_t level)
{
  HAL_StatusTypeDef status;

  if (port == NULL || !port->ready || pin > 15U)
  {
    return HAL_ERROR;
  }
  if (pca_lock() != HAL_OK)
  {
    return HAL_BUSY;
  }
  status = pca9555_DigitalWrite(&port->dev, pin,
                                level ? GPIO_PIN_SET : GPIO_PIN_RESET);
  pca_unlock();

  if (status != HAL_OK)
  {
    port->err_count++;
  }
  return status;
}

HAL_StatusTypeDef PCA_PortRead(PCA9555_PortTypeDef *port, uint8_t pin, uint8_t *level)
{
  HAL_StatusTypeDef status;

  if (port == NULL || !port->ready || level == NULL || pin > 15U)
  {
    return HAL_ERROR;
  }
  if (pca_lock() != HAL_OK)
  {
    return HAL_BUSY;
  }
  status = pca9555_digitalRead(&port->dev, pin, level);
  pca_unlock();

  if (status != HAL_OK)
  {
    port->err_count++;
  }
  return status;
}

HAL_StatusTypeDef PCA_PortSetDirection(PCA9555_PortTypeDef *port, uint16_t config)
{
  HAL_StatusTypeDef status;
  uint8_t low  = (uint8_t)(config & 0xFFU);
  uint8_t high = (uint8_t)(config >> 8);

  if (port == NULL || !port->ready)
  {
    return HAL_ERROR;
  }
  if (pca_lock() != HAL_OK)
  {
    return HAL_BUSY;
  }

  /* 0x06 = Port0 方向，0x07 = Port1 方向 */
  status = HAL_I2C_Mem_Write(port->dev.hi2c, port->dev.addr,
                             PCA9555_CB_CONFIG_PORTS, 1, &low, 1, 10);
  if (status == HAL_OK)
  {
    status = HAL_I2C_Mem_Write(port->dev.hi2c, port->dev.addr,
                               PCA9555_CB_CONFIG_PORTS + 1, 1, &high, 1, 10);
  }
  pca_unlock();

  if (status != HAL_OK)
  {
    port->err_count++;
  }
  return status;
}

HAL_StatusTypeDef PCA_PortWriteAll(PCA9555_PortTypeDef *port, uint16_t value)
{
  HAL_StatusTypeDef status;
  uint8_t low  = (uint8_t)(value & 0xFFU);
  uint8_t high = (uint8_t)(value >> 8);

  if (port == NULL || !port->ready)
  {
    return HAL_ERROR;
  }
  if (pca_lock() != HAL_OK)
  {
    return HAL_BUSY;
  }

  /* 0x02 = Port0 输出锁存器，0x03 = Port1 输出锁存器 */
  status = HAL_I2C_Mem_Write(port->dev.hi2c, port->dev.addr,
                             PCA9555_CB_OUTPUTS_PORTS, 1, &low, 1, 10);
  if (status == HAL_OK)
  {
    status = HAL_I2C_Mem_Write(port->dev.hi2c, port->dev.addr,
                               PCA9555_CB_OUTPUTS_PORTS + 1, 1, &high, 1, 10);
  }
  pca_unlock();

  if (status != HAL_OK)
  {
    port->err_count++;
  }
  return status;
}

HAL_StatusTypeDef PCA_PortReadAll(PCA9555_PortTypeDef *port, uint16_t *value)
{
  HAL_StatusTypeDef status;
  uint8_t low = 0;
  uint8_t high = 0;

  if (port == NULL || !port->ready || value == NULL)
  {
    return HAL_ERROR;
  }
  if (pca_lock() != HAL_OK)
  {
    return HAL_BUSY;
  }

  /* 直接读输入口两个寄存器：0x00=Port0，0x01=Port1 */
  status = HAL_I2C_Mem_Read(port->dev.hi2c, port->dev.addr,
                            PCA9555_CB_INPUTS_PORTS, 1, &low, 1, 10);
  if (status == HAL_OK)
  {
    status = HAL_I2C_Mem_Read(port->dev.hi2c, port->dev.addr,
                              PCA9555_CB_INPUTS_PORTS + 1, 1, &high, 1, 10);
  }
  pca_unlock();

  if (status == HAL_OK)
  {
    *value = ((uint16_t)high << 8) | low;
  }
  else
  {
    port->err_count++;
  }
  return status;
}

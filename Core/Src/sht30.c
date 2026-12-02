/**
  ******************************************************************************
  * @file    sht30.c
  * @brief   SHT30 温湿度传感器驱动（HAL 硬件 I2C，非阻塞状态机）
  ******************************************************************************
  */
#include "sht30.h"
#include "i2c_bus.h"

/* 命令与时间参数 */
#define SHT30_CMD_SOFT_RESET      0x30A2U
#define SHT30_CMD_MEASURE_HIGH    0x2C06U   /* 单次测量，高重复性，禁止时钟拉伸 */
#define SHT30_MEASURE_WAIT_MS     20U       /* 高重复性最长 15 ms，留 5 ms 余量 */
#define SHT30_RESET_WAIT_MS       3U        /* 软复位最长 1.5 ms */
#define SHT30_CMD_TIMEOUT_MS      10U
#define SHT30_READ_TIMEOUT_MS     20U

static SHT30_Status sht30_map_hal(HAL_StatusTypeDef status)
{
  switch (status)
  {
    case HAL_OK:      return SHT30_OK;
    case HAL_BUSY:    return SHT30_BUSY;
    case HAL_TIMEOUT: return SHT30_ERR_TIMEOUT;
    case HAL_ERROR:
    default:          return SHT30_ERR_NACK;
  }
}

static SHT30_Status sht30_write_cmd(SHT30_HandleTypeDef *dev, uint16_t cmd)
{
  uint8_t buf[2];
  SHT30_Status status;

  buf[0] = (uint8_t)(cmd >> 8);
  buf[1] = (uint8_t)(cmd & 0xFFU);

  if (I2C_BusAcquire(I2C_OWNER_SHT30, 5) != HAL_OK)
  {
    return SHT30_BUSY;
  }
  status = sht30_map_hal(HAL_I2C_Master_Transmit(dev->hi2c, dev->addr_w,
                                                 buf, 2, SHT30_CMD_TIMEOUT_MS));
  I2C_BusRelease(I2C_OWNER_SHT30);
  return status;
}

uint8_t SHT30_Crc8(const uint8_t *data, uint8_t len)
{
  uint8_t crc = 0xFFU;
  uint8_t i, bit;

  for (i = 0; i < len; i++)
  {
    crc ^= data[i];
    for (bit = 0; bit < 8U; bit++)
    {
      if (crc & 0x80U)
      {
        crc = (uint8_t)((crc << 1) ^ 0x31U);
      }
      else
      {
        crc = (uint8_t)(crc << 1);
      }
    }
  }
  return crc;
}

SHT30_Status SHT30_Init(SHT30_HandleTypeDef *dev, I2C_HandleTypeDef *hi2c, uint8_t addr7)
{
  if (dev == NULL || hi2c == NULL)
  {
    return SHT30_ERR_PARAM;
  }

  dev->hi2c          = hi2c;
  dev->addr_w        = (uint16_t)(addr7 << 1);
  dev->addr_r        = (uint16_t)((addr7 << 1) | 0x01U);
  dev->state         = SHT30_STATE_IDLE;
  dev->tick          = 0;
  dev->temperature   = 0.0f;
  dev->humidity      = 0.0f;
  dev->ok_count      = 0;
  dev->crc_err_count = 0;
  dev->bus_err_count = 0;

  return SHT30_OK;
}

SHT30_Status SHT30_Probe(SHT30_HandleTypeDef *dev)
{
  SHT30_Status status;

  if (dev == NULL || dev->hi2c == NULL)
  {
    return SHT30_ERR_PARAM;
  }

  if (I2C_BusAcquire(I2C_OWNER_SHT30, 5) != HAL_OK)
  {
    return SHT30_BUSY;
  }
  status = sht30_map_hal(HAL_I2C_IsDeviceReady(dev->hi2c, dev->addr_w, 3, 10));
  I2C_BusRelease(I2C_OWNER_SHT30);
  return status;
}

SHT30_Status SHT30_SoftReset(SHT30_HandleTypeDef *dev)
{
  SHT30_Status status;

  if (dev == NULL || dev->hi2c == NULL)
  {
    return SHT30_ERR_PARAM;
  }
  if (dev->state != SHT30_STATE_IDLE)
  {
    return SHT30_ERR_STATE;
  }

  status = sht30_write_cmd(dev, SHT30_CMD_SOFT_RESET);
  if (status != SHT30_OK)
  {
    dev->bus_err_count++;
    return status;
  }

  dev->state = SHT30_STATE_RESET_WAIT;
  dev->tick  = HAL_GetTick();
  return SHT30_BUSY;
}

SHT30_Status SHT30_StartMeasurement(SHT30_HandleTypeDef *dev)
{
  SHT30_Status status;

  if (dev == NULL || dev->hi2c == NULL)
  {
    return SHT30_ERR_PARAM;
  }
  if (dev->state != SHT30_STATE_IDLE)
  {
    return (dev->state == SHT30_STATE_MEASURING) ? SHT30_BUSY : SHT30_ERR_STATE;
  }

  status = sht30_write_cmd(dev, SHT30_CMD_MEASURE_HIGH);
  if (status != SHT30_OK)
  {
    dev->bus_err_count++;
    return status;
  }

  dev->state = SHT30_STATE_MEASURING;
  dev->tick  = HAL_GetTick();
  return SHT30_BUSY;
}

SHT30_Status SHT30_Poll(SHT30_HandleTypeDef *dev)
{
  uint8_t buf[6];
  uint16_t raw_t, raw_h;
  HAL_StatusTypeDef hal_status;

  if (dev == NULL || dev->hi2c == NULL)
  {
    return SHT30_ERR_PARAM;
  }

  switch (dev->state)
  {
    case SHT30_STATE_IDLE:
      return SHT30_ERR_STATE;

    case SHT30_STATE_RESET_WAIT:
      if ((HAL_GetTick() - dev->tick) >= SHT30_RESET_WAIT_MS)
      {
        dev->state = SHT30_STATE_IDLE;
      }
      return SHT30_BUSY;

    case SHT30_STATE_MEASURING:
      if ((HAL_GetTick() - dev->tick) < SHT30_MEASURE_WAIT_MS)
      {
        return SHT30_BUSY;
      }
      break;

    default:
      dev->state = SHT30_STATE_IDLE;
      return SHT30_ERR_STATE;
  }

  /* 一次读 6 字节：T_MSB T_LSB T_CRC RH_MSB RH_LSB RH_CRC */
  if (I2C_BusAcquire(I2C_OWNER_SHT30, 5) != HAL_OK)
  {
    return SHT30_BUSY;                 /* 总线被占用，保留状态，下轮再读 */
  }
  hal_status = HAL_I2C_Master_Receive(dev->hi2c, dev->addr_r, buf, 6,
                                      SHT30_READ_TIMEOUT_MS);
  I2C_BusRelease(I2C_OWNER_SHT30);
  if (hal_status != HAL_OK)
  {
    dev->state = SHT30_STATE_IDLE;
    dev->bus_err_count++;
    return sht30_map_hal(hal_status);
  }

  /* 任一 CRC 失败都整帧丢弃，不更新温湿度 */
  if ((SHT30_Crc8(&buf[0], 2) != buf[2]) ||
      (SHT30_Crc8(&buf[3], 2) != buf[5]))
  {
    dev->state = SHT30_STATE_IDLE;
    dev->crc_err_count++;
    return SHT30_ERR_CRC;
  }

  raw_t = (uint16_t)(((uint16_t)buf[0] << 8) | buf[1]);
  raw_h = (uint16_t)(((uint16_t)buf[3] << 8) | buf[4]);

  dev->temperature = -45.0f + 175.0f * (float)raw_t / 65535.0f;
  dev->humidity    = 100.0f * (float)raw_h / 65535.0f;
  dev->ok_count++;
  dev->state = SHT30_STATE_IDLE;

  return SHT30_OK;
}

SHT30_Status SHT30_ReadBlocking(SHT30_HandleTypeDef *dev, float *temperature, float *humidity)
{
  uint32_t start;
  SHT30_Status status;

  if (dev == NULL || temperature == NULL || humidity == NULL)
  {
    return SHT30_ERR_PARAM;
  }

  /* 若刚软复位，先等它回到空闲，最多 10 ms */
  start = HAL_GetTick();
  while (dev->state == SHT30_STATE_RESET_WAIT && (HAL_GetTick() - start) < 10U)
  {
    SHT30_Poll(dev);
    HAL_Delay(1);
  }

  status = SHT30_StartMeasurement(dev);
  if (status != SHT30_BUSY)
  {
    return status;
  }

  start = HAL_GetTick();
  while ((HAL_GetTick() - start) < 100U)
  {
    status = SHT30_Poll(dev);
    if (status == SHT30_OK)
    {
      *temperature = dev->temperature;
      *humidity    = dev->humidity;
      return SHT30_OK;
    }
    if (status != SHT30_BUSY)
    {
      return status;
    }
    HAL_Delay(1);
  }

  return SHT30_ERR_TIMEOUT;
}

const char *SHT30_StatusString(SHT30_Status status)
{
  switch (status)
  {
    case SHT30_OK:          return "OK";
    case SHT30_BUSY:        return "BUSY";
    case SHT30_ERR_NACK:    return "NACK";
    case SHT30_ERR_TIMEOUT: return "TIMEOUT";
    case SHT30_ERR_CRC:     return "CRC";
    case SHT30_ERR_STATE:   return "STATE";
    case SHT30_ERR_PARAM:   return "PARAM";
    default:                return "UNKNOWN";
  }
}

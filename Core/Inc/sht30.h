/**
  ******************************************************************************
  * @file    sht30.h
  * @brief   SHT30 温湿度传感器驱动（HAL 硬件 I2C，非阻塞状态机）
  *
  * 特性：
  *   1. 单次测量，不发周期模式命令，空闲时总线完全释放；
  *   2. 软复位命令 0x30A2；
  *   3. 温度、湿度各带 CRC8（多项式 0x31，初值 0xFF），任一失败丢弃整帧；
  *   4. SHT30_Poll() 只做一次短 I2C 传输，不 HAL_Delay，不阻塞读卡与开门。
  *
  * 用法（主循环内）：
  *   SHT30_Poll(&sht30);                      // 每轮调用一次，返回 SHT30_OK 表示有新数据
  *   if (每 2 秒) SHT30_StartMeasurement(&sht30);
  ******************************************************************************
  */
#ifndef __SHT30_H__
#define __SHT30_H__

#ifdef __cplusplus
extern "C" {
#endif

#include "main.h"

/* 7 位地址：ADDR 接 GND 为 0x44，接 VDD 为 0x45 */
#define SHT30_ADDR_GND          0x44U
#define SHT30_ADDR_VDD          0x45U

typedef enum
{
  SHT30_OK = 0,          /* 操作成功；Poll 返回它表示温度湿度已更新 */
  SHT30_BUSY,            /* 正在测量或等待复位，稍后再 Poll */
  SHT30_ERR_NACK,        /* 器件无应答（未接线、地址错、总线被拉低） */
  SHT30_ERR_TIMEOUT,     /* I2C 超时 */
  SHT30_ERR_CRC,         /* CRC 校验失败，本帧已丢弃 */
  SHT30_ERR_STATE,       /* 当前状态不允许该操作 */
  SHT30_ERR_PARAM        /* 参数为空 */
} SHT30_Status;

typedef enum
{
  SHT30_STATE_IDLE = 0,
  SHT30_STATE_RESET_WAIT,
  SHT30_STATE_MEASURING
} SHT30_State;

typedef struct
{
  I2C_HandleTypeDef *hi2c;
  uint16_t           addr_w;          /* 8 位写地址 */
  uint16_t           addr_r;          /* 8 位读地址 */
  SHT30_State        state;
  uint32_t           tick;            /* 状态进入时刻 */
  float              temperature;     /* ℃，仅在 CRC 通过后更新 */
  float              humidity;        /* %RH，仅在 CRC 通过后更新 */
  uint32_t           ok_count;
  uint32_t           crc_err_count;
  uint32_t           bus_err_count;
} SHT30_HandleTypeDef;

/* 初始化：只记录句柄与地址，不访问总线 */
SHT30_Status SHT30_Init(SHT30_HandleTypeDef *dev, I2C_HandleTypeDef *hi2c, uint8_t addr7);

/* 探测器件是否存在（3 次尝试，每次 10 ms，最长 30 ms） */
SHT30_Status SHT30_Probe(SHT30_HandleTypeDef *dev);

/* 软复位：发命令后进入等待，Poll 会在 3 ms 后回到 IDLE */
SHT30_Status SHT30_SoftReset(SHT30_HandleTypeDef *dev);

/* 启动一次单次测量（高重复性，命令 0x2C06），立即返回 BUSY */
SHT30_Status SHT30_StartMeasurement(SHT30_HandleTypeDef *dev);

/* 状态机推进，主循环每轮调用一次 */
SHT30_Status SHT30_Poll(SHT30_HandleTypeDef *dev);

/* 仅测试用：内部最多等待 100 ms，主循环中禁止调用 */
SHT30_Status SHT30_ReadBlocking(SHT30_HandleTypeDef *dev, float *temperature, float *humidity);

/* CRC8：多项式 0x31，初值 0xFF */
uint8_t SHT30_Crc8(const uint8_t *data, uint8_t len);

const char *SHT30_StatusString(SHT30_Status status);

#ifdef __cplusplus
}
#endif

#endif /* __SHT30_H__ */

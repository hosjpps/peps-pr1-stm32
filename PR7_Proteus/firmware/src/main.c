#include "stm32f1xx.h"
#include <stdint.h>

/* Значения по умолчанию переопределяются ключом -D (-DADC_CHANNEL=4U):
   так Makefile собирает все прошивки. Остальное - листинг 9.20.
   AVG_N - доп. задание (среднее по AVG_N отсчётам), 0 - не входит. */
#ifndef ADC_CHANNEL
#define ADC_CHANNEL 3U
#endif
#ifndef USE_ADC_INTERRUPT
#define USE_ADC_INTERRUPT 0U
#endif
#ifndef VREF_MV
#define VREF_MV 3300UL
#endif
#ifndef AVG_N
#define AVG_N 0U
#endif

static volatile uint16_t adc_sample;
static volatile uint8_t adc_ready;

static void Clock_HSI8_Init(void)
{
    RCC->CR |= RCC_CR_HSION;
    while ((RCC->CR & RCC_CR_HSIRDY) == 0U) { }
    RCC->CFGR &= ~(RCC_CFGR_SW | RCC_CFGR_HPRE |
                   RCC_CFGR_PPRE1 | RCC_CFGR_PPRE2);
    RCC->CFGR |= RCC_CFGR_SW_HSI;
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_HSI) { }
    SystemCoreClockUpdate();
}

static void USART1_Init(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_USART1EN;
    GPIOA->CRH &= ~(GPIO_CRH_MODE9 | GPIO_CRH_CNF9);
    GPIOA->CRH |= GPIO_CRH_MODE9_1 | GPIO_CRH_CNF9_1;
    USART1->BRR = 0x0341U;             /* 9600 бод при 8 МГц. */
    USART1->CR1 = USART_CR1_TE | USART_CR1_UE;
}

static void USART1_Char(char c)
{
    while ((USART1->SR & USART_SR_TXE) == 0U) { }
    USART1->DR = (uint16_t)c;
}

static void USART1_String(const char *s)
{
    while (*s != '\0') USART1_Char(*s++);
}

static void USART1_UInt(uint32_t value)
{
    char buf[11]; uint32_t i = 0U;
    if (value == 0U) { USART1_Char('0'); return; }
    while (value != 0U) {
        buf[i++] = (char)('0' + (value % 10U));
        value /= 10U;
    }
    while (i != 0U) USART1_Char(buf[--i]);
}

static uint32_t ADC1_Init(uint8_t channel)
{
    uint32_t shift;
    if (channel > 7U) return 0U;
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_ADC1EN;
    RCC->CFGR &= ~RCC_CFGR_ADCPRE;     /* PCLK2 / 2 = 4 МГц. */
    shift = (uint32_t)channel * 4U;
    GPIOA->CRL &= ~(0xFUL << shift);   /* MODE=00, CNF=00. */
    ADC1->CR1 = 0U;
    ADC1->CR2 = 0U;
    ADC1->SQR1 = 0U;
    ADC1->SQR2 = 0U;
    ADC1->SQR3 = (uint32_t)channel;
    ADC1->SMPR2 &= ~(0x7UL << ((uint32_t)channel * 3U));
    ADC1->SMPR2 |= (0x5UL << ((uint32_t)channel * 3U));
    ADC1->CR2 |= ADC_CR2_ADON;
    for (volatile uint32_t i = 0U; i < 200U; ++i) { __NOP(); }
    ADC1->CR2 |= ADC_CR2_RSTCAL;
    while ((ADC1->CR2 & ADC_CR2_RSTCAL) != 0U) { }
    ADC1->CR2 |= ADC_CR2_CAL;
    while ((ADC1->CR2 & ADC_CR2_CAL) != 0U) { }
    ADC1->CR2 |= ADC_CR2_EXTSEL | ADC_CR2_EXTTRIG;
#if USE_ADC_INTERRUPT
    adc_ready = 0U;
    ADC1->CR1 |= ADC_CR1_EOCIE;
    NVIC_EnableIRQ(ADC1_2_IRQn);
    __enable_irq();
#endif
    return 1U;
}

static uint32_t ADC1_Read(uint16_t *sample)
{
    uint32_t timeout = 1000000UL;
#if USE_ADC_INTERRUPT
    adc_ready = 0U;
    ADC1->CR2 |= ADC_CR2_SWSTART;
    while ((adc_ready == 0U) && (timeout != 0U)) --timeout;
    if (adc_ready == 0U) return 0U;
    *sample = adc_sample;
#else
    ADC1->CR2 |= ADC_CR2_SWSTART;
    while (((ADC1->SR & ADC_SR_EOC) == 0U) && (timeout != 0U)) --timeout;
    if (timeout == 0U) return 0U;
    *sample = (uint16_t)(ADC1->DR & 0x0FFFU);
#endif
    return 1U;
}

void ADC1_2_IRQHandler(void)
{
    if ((ADC1->SR & ADC_SR_EOC) != 0U) {
        adc_sample = (uint16_t)(ADC1->DR & 0x0FFFU);
        adc_ready = 1U;
    }
}

#if AVG_N
static uint16_t avg_win[AVG_N];
static uint32_t avg_sum, avg_idx, avg_cnt;

static uint32_t Avg_Update(uint16_t code)
{
    avg_sum += code;
    avg_sum -= avg_win[avg_idx];
    avg_win[avg_idx] = code;
    avg_idx = (avg_idx + 1U) % AVG_N;
    if (avg_cnt < AVG_N) ++avg_cnt;
    return (avg_sum + avg_cnt / 2U) / avg_cnt;
}
#endif

int main(void)
{
    Clock_HSI8_Init();
    USART1_Init();
    if (ADC1_Init(ADC_CHANNEL) == 0U) {
        USART1_String("ADC INIT ERROR\r\n");
        while (1) { }
    }
    while (1) {
        uint16_t code;
        if (ADC1_Read(&code) != 0U) {
#if AVG_N
            uint32_t avg = Avg_Update(code);
            uint32_t mv = (avg * VREF_MV + 2047U) / 4095U;
            USART1_String("ADC="); USART1_UInt(code);
            USART1_String(" AVG="); USART1_UInt(avg);
#else
            uint32_t mv = ((uint32_t)code * VREF_MV + 2047U) / 4095U;
            USART1_String("ADC="); USART1_UInt(code);
#endif
            USART1_String(" U="); USART1_UInt(mv);
            USART1_String(" mV\r\n");
        } else {
            USART1_String("ADC TIMEOUT\r\n");
        }
        for (volatile uint32_t d = 0U; d < 250000U; ++d) { __NOP(); }
    }
}

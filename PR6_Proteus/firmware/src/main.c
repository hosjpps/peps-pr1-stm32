#include "stm32f1xx.h"
#include <stdint.h>

/* Значения по умолчанию можно переопределить ключом компилятора (-DTEST_CODE=95U): так собираются
   все прошивки из Makefile; сам текст программы – листинг 9.17 без изменений. */
#ifndef RUN_RAMP
#define RUN_RAMP   0U
#endif
#ifndef TEST_CODE
#define TEST_CODE  128U
#endif
#ifndef STEP_MS
#define STEP_MS    1U
#endif

static volatile uint8_t dac_code = 0U;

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

static void R2R_Init(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN;
    GPIOA->CRL = 0x22222222U;          /* PA0–PA7: push-pull, 2 МГц. */
    GPIOA->BSRR = 0x00FF0000U;
}

static void R2R_Write(uint8_t code)
{
    uint32_t reset_mask = ((uint32_t)(~code) & 0xFFU) << 16;
    GPIOA->BSRR = reset_mask | (uint32_t)code;
}

static void TIM2_Ramp_Init(uint16_t step_ms)
{
    if (step_ms == 0U) step_ms = 1U;
    RCC->APB1ENR |= RCC_APB1ENR_TIM2EN;
    TIM2->CR1 = 0U;
    TIM2->PSC = 7999U;                 /* 8 МГц / 8000 = 1 кГц. */
    TIM2->ARR = (uint32_t)step_ms - 1U;
    TIM2->CNT = 0U;
    TIM2->EGR = TIM_EGR_UG;
    TIM2->SR = 0U;
    TIM2->DIER = TIM_DIER_UIE;
    NVIC_EnableIRQ(TIM2_IRQn);
    TIM2->CR1 = TIM_CR1_CEN;
}

void TIM2_IRQHandler(void)
{
    if ((TIM2->SR & TIM_SR_UIF) != 0U) {
        TIM2->SR &= ~TIM_SR_UIF;
        dac_code++;
        R2R_Write(dac_code);
    }
}

int main(void)
{
    Clock_HSI8_Init();
    R2R_Init();
    if (RUN_RAMP != 0U) {
        dac_code = 0U;
        R2R_Write(dac_code);
        TIM2_Ramp_Init(STEP_MS);
        __enable_irq();
    } else {
        R2R_Write((uint8_t)TEST_CODE);
    }
    while (1) { }
}

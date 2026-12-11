#include "stm32f1xx.h"
#include <stdint.h>

/* Параметры можно переопределить ключом компилятора, например
   -DPWM_FREQUENCY_HZ=400UL -DPWM_DUTY_PERCENT=30U -DPWM_INVERT=1U. */
#ifndef PWM_FREQUENCY_HZ
#define PWM_FREQUENCY_HZ  1000UL
#endif
#ifndef PWM_DUTY_PERCENT
#define PWM_DUTY_PERCENT  25U
#endif
#ifndef PWM_INVERT
#define PWM_INVERT        0U   /* 1 – инверсия выхода (CC2P = 1) */
#endif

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

static void TIM2_CH2_SetDuty(uint8_t percent)
{
    uint32_t counts = (uint32_t)TIM2->ARR + 1UL;
    if (percent < 1U) percent = 1U;
    if (percent > 99U) percent = 99U;
    TIM2->CCR2 = (counts * percent + 50UL) / 100UL;
}

static void TIM2_CH2_PWM_Init(uint32_t frequency_hz,
                              uint8_t duty_percent)
{
    uint32_t counts;
    if (frequency_hz == 0UL) frequency_hz = 1UL;
    counts = 1000000UL / frequency_hz;
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN;
    RCC->APB1ENR |= RCC_APB1ENR_TIM2EN;
    RCC->APB1RSTR |= RCC_APB1RSTR_TIM2RST;
    RCC->APB1RSTR &= ~RCC_APB1RSTR_TIM2RST;
    GPIOA->CRL &= ~(GPIO_CRL_MODE1 | GPIO_CRL_CNF1);
    GPIOA->CRL |= GPIO_CRL_MODE1_1 | GPIO_CRL_CNF1_1;
    TIM2->CR1 = 0U;
    TIM2->PSC = 7U;                    /* 8 МГц / 8 = 1 МГц. */
    TIM2->ARR = counts - 1UL;
    TIM2->CCMR1 = TIM_CCMR1_OC2M_2 | TIM_CCMR1_OC2M_1 |
                  TIM_CCMR1_OC2PE;     /* PWM mode 1. */
    TIM2->CCER = TIM_CCER_CC2E | (PWM_INVERT ? TIM_CCER_CC2P : 0U);
    TIM2->CR1 = TIM_CR1_ARPE;
    TIM2_CH2_SetDuty(duty_percent);
    TIM2->CNT = 0U;
    TIM2->EGR = TIM_EGR_UG;
    TIM2->SR = 0U;
    TIM2->CR1 |= TIM_CR1_CEN;
}

int main(void)
{
    Clock_HSI8_Init();
    TIM2_CH2_PWM_Init(PWM_FREQUENCY_HZ, PWM_DUTY_PERCENT);
    while (1) { }
}

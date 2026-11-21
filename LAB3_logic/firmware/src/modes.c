/*
 * Лабораторная работа № 3, задание для самостоятельной работы 2. Режим светодиода (PA1) выбирают S2 (PB9) и
 * S1 (PB8), S1 — младший бит:  S2S1 = 00 — выключен;  01 — мигание медленно (1 Гц);  10 — мигание быстро (5 Гц);
 * 11 — включён постоянно. Время идёт по SysTick (1 мс); при смене режима фаза мигания начинается заново
 * со включённого светодиода.
 */
#include "stm32f1xx.h"

#ifndef ACTIVE_LOW
#define ACTIVE_LOW 0
#endif
#define SLOW_MS 500U                  // полупериод медленного мигания
#define FAST_MS 100U                  // полупериод быстрого мигания
#define LED_BIT (1U << 1)             // PA1

static void wait_ms(uint32_t n)
{
    while (n--) {
        while ((SysTick->CTRL & SysTick_CTRL_COUNTFLAG_Msk) == 0U);
    }
}

int main(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_IOPBEN;

    GPIOA->BRR = LED_BIT;
    GPIOA->CRL &= ~(0xFU << 4);
    GPIOA->CRL |=  (0x2U << 4);               // PA1: выход push-pull

    GPIOB->CRH &= ~0xFFU;
    GPIOB->CRH |=  0x88U;                     // PB8, PB9: входы с подтяжкой
    GPIOB->ODR |=  (0x3U << 8);               // подтяжка вверх

    SysTick->LOAD = 8000U - 1U;
    SysTick->VAL  = 0U;
    SysTick->CTRL = SysTick_CTRL_CLKSOURCE_Msk | SysTick_CTRL_ENABLE_Msk;

    uint32_t mode = 0xFFU;                    // заведомо не равен ни одному режиму: первый проход начнёт отсчёт
    uint32_t t = 0U;                          // время в текущем режиме, мс
    while (1) {
        wait_ms(1);
        uint32_t now = (GPIOB->IDR >> 8) & 0x3U;      // S2S1 -> биты 1..0
#if ACTIVE_LOW
        now = ~now & 0x3U;
#endif
        if (now != mode) {
            mode = now;
            t = 0U;
        }
        uint32_t on;
        switch (mode) {
        case 0:  on = 0U; break;                                  // 00 — выключен
        case 1:  on = ((t / SLOW_MS) & 1U) == 0U; break;          // 01 — медленно
        case 2:  on = ((t / FAST_MS) & 1U) == 0U; break;          // 10 — быстро
        default: on = 1U; break;                                  // 11 — постоянно
        }
        if (on)
            GPIOA->BSRR = LED_BIT;
        else
            GPIOA->BSRR = LED_BIT << 16;
        t++;
    }
}

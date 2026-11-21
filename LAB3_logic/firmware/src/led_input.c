/*
 * Лабораторная работа № 3, задание 3. Опрос входа PA0 (генератор логических уровней S1) и светодиод на PA1.
 * Низкий уровень на PA0 — светодиод горит, высокий — погашен. PA0 — вход с подтяжкой (CNF = 10, MODE = 00);
 * направление подтяжки задаёт бит ODR0: 1 — к VDD (pull-up), 0 — к GND (pull-down, сборка с -DPULL_UP=0).
 * Светодиод подключён анодом к PA1 через резистор, катодом к GND: на PA1 «1» — горит, «0» — погашен.
 */
#include "stm32f1xx.h"

#ifndef PULL_UP
#define PULL_UP 1
#endif

int main(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN;      // включение тактирования порта A

    // PA0: вход с подтяжкой (CNF0 = 10, MODE0 = 00)
    GPIOA->CRL &= ~(0xFU << 0);              // очистка конфигурации PA0
    GPIOA->CRL |=  (0x8U << 0);              // 0b1000: CNF = 10, MODE = 00
#if PULL_UP
    GPIOA->ODR |=  (1U << 0);                // ODR0 = 1: подтяжка вверх
#else
    GPIOA->ODR &= ~(1U << 0);                // ODR0 = 0: подтяжка вниз
#endif

    // PA1: выход push-pull, 2 МГц (MODE1 = 10, CNF1 = 00)
    GPIOA->CRL &= ~(0xFU << 4);
    GPIOA->CRL |=  (0x2U << 4);

    while (1) {
        if ((GPIOA->IDR & (1U << 0)) == 0U)  // на входе низкий уровень
            GPIOA->BSRR = (1U << 1);         // светодиод включить (PA1 = 1)
        else
            GPIOA->BSRR = (1U << (1 + 16));  // светодиод выключить (PA1 = 0)
    }
}

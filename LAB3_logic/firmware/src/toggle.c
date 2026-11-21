/*
 * Лабораторная работа № 3, задание для самостоятельной работы 1. Переключатель-инвертор: каждое «нажатие»
 * S1 (PB8) меняет состояние светодиода на PA1 на противоположное. Подавление дребезга: новое состояние S1
 * принимается, только если оно продержалось DEBOUNCE_MS опросов подряд (опрос раз в 1 мс по SysTick).
 * Нажатие — переход в активное состояние: для генератора это «0» -> «1» (ACTIVE_LOW = 0), для кнопки на GND —
 * «1» -> «0» (-DACTIVE_LOW=1). Сборка с -DNAIVE — опрос без фильтра (для сравнения, показывает дребезг).
 */
#include "stm32f1xx.h"

#ifndef ACTIVE_LOW
#define ACTIVE_LOW 0
#endif
#define DEBOUNCE_MS 10U
#define S1_BIT  (1U << 8)             // PB8
#define LED_BIT (1U << 1)             // PA1

#ifndef NAIVE
static void wait_ms(uint32_t n)
{
    while (n--) {
        while ((SysTick->CTRL & SysTick_CTRL_COUNTFLAG_Msk) == 0U);
    }
}
#endif

/* 1 — S1 в активном состоянии («нажат»), 0 — нет. */
static uint32_t pressed(void)
{
    uint32_t level = (GPIOB->IDR & S1_BIT) ? 1U : 0U;
    return level ^ ACTIVE_LOW;
}

int main(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_IOPBEN;

    GPIOA->BRR = LED_BIT;                     // светодиод погашен до перевода PA1 в режим выхода
    GPIOA->CRL &= ~(0xFU << 4);
    GPIOA->CRL |=  (0x2U << 4);               // PA1: выход push-pull, 2 МГц

    GPIOB->CRH &= ~0xFU;
    GPIOB->CRH |=  0x8U;                      // PB8: вход с подтяжкой
    GPIOB->ODR |=  S1_BIT;                    // подтяжка вверх

    SysTick->LOAD = 8000U - 1U;
    SysTick->VAL  = 0U;
    SysTick->CTRL = SysTick_CTRL_CLKSOURCE_Msk | SysTick_CTRL_ENABLE_Msk;

#ifdef NAIVE
    uint32_t prev = pressed();
    while (1) {
        uint32_t now = pressed();
        if (now && !prev) {                   // любой фронт, в том числе от дребезга
            GPIOA->ODR ^= LED_BIT;
        }
        prev = now;
    }
#else
    uint32_t stable = pressed();              // подтверждённое состояние (при включении — без ложного нажатия)
    uint32_t count  = 0U;                     // сколько опросов подряд S1 отличается от подтверждённого
    while (1) {
        wait_ms(1);
        uint32_t now = pressed();
        if (now == stable) {
            count = 0U;                       // отличие было коротким (дребезг, помеха) — забываем
        } else if (++count >= DEBOUNCE_MS) {
            stable = now;                     // новое состояние устойчиво
            count = 0U;
            if (stable) {
                GPIOA->ODR ^= LED_BIT;        // переключатель-инвертор: только по нажатию, не по отпусканию
            }
        }
    }
#endif
}

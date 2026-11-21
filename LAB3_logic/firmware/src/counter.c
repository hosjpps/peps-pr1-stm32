/*
 * Лабораторная работа № 3, задание для самостоятельной работы 3. Счётчик «нажатий» S1 (PB8): каждое нажатие
 * увеличивает число на индикаторе на 1, после 9 — сброс в 0. Число показывает один разряд (единицы, PC1), поэтому
 * динамическая индикация не нужна: катод PC1 постоянно включён, код цифры записывается в PA0–PA6 только
 * при изменении числа. Дребезг подавляется так же, как в toggle.c (10 опросов по 1 мс подряд).
 */
#include "stm32f1xx.h"

#ifndef ACTIVE_LOW
#define ACTIVE_LOW 0
#endif
#define DEBOUNCE_MS 10U
#define S1_BIT     (1U << 8)          // PB8
#define CATH_TENS  (1U << 0)          // PC0 — левый разряд, не используется, остаётся погашенным
#define CATH_ONES  (1U << 1)          // PC1 — правый разряд (единицы)

static const uint8_t digit_code[10] = {
    0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F
};

static void wait_ms(uint32_t n)
{
    while (n--) {
        while ((SysTick->CTRL & SysTick_CTRL_COUNTFLAG_Msk) == 0U);
    }
}

static uint32_t pressed(void)
{
    uint32_t level = (GPIOB->IDR & S1_BIT) ? 1U : 0U;
    return level ^ ACTIVE_LOW;
}

int main(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_IOPBEN | RCC_APB2ENR_IOPCEN;

    GPIOA->CRL = 0x22222222;                  // PA0–PA7: сегменты
    GPIOC->BSRR = CATH_TENS | CATH_ONES;
    GPIOC->CRL &= ~0xFFU;
    GPIOC->CRL |=  0x22U;                     // PC0, PC1: выходы push-pull
    GPIOB->CRH &= ~0xFU;
    GPIOB->CRH |=  0x8U;                      // PB8: вход с подтяжкой
    GPIOB->ODR |=  S1_BIT;

    SysTick->LOAD = 8000U - 1U;
    SysTick->VAL  = 0U;
    SysTick->CTRL = SysTick_CTRL_CLKSOURCE_Msk | SysTick_CTRL_ENABLE_Msk;

    uint32_t count = 0U;
    GPIOA->ODR = digit_code[count];           // начальное показание «0»
    GPIOC->BRR = CATH_ONES;                   // разряд единиц включён постоянно

    uint32_t stable = pressed();
    uint32_t same_not = 0U;
    while (1) {
        wait_ms(1);
        uint32_t now = pressed();
        if (now == stable) {
            same_not = 0U;
        } else if (++same_not >= DEBOUNCE_MS) {
            stable = now;
            same_not = 0U;
            if (stable) {                     // счёт — только по нажатию
                if (++count > 9U) {
                    count = 0U;               // после 9 — сброс в 0
                }
                GPIOA->ODR = digit_code[count];
            }
        }
    }
}

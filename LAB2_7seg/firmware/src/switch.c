/*
 * Лабораторная работа № 2, задание 5.1. Переключение значения на индикаторе по входу PB0.
 * По умолчанию (PB0 = 1, подтяжка к VDD) показывается текущий год 2026;
 * при активном уровне «0» на PB0 (кнопка или генератор логических уровней) — год рождения 2006.
 */
#include "stm32f1xx.h"

/* Число проходов пустого цикла на одну единицу задержки: delay(2) занимает около 2 мс (1 такт на команду, 8 МГц). */
#define DELAY_K 888U

void delay(volatile uint32_t t)
{
    for (volatile uint32_t i = 0; i < t * DELAY_K; i++);
}

static const uint8_t digit_code[10] = {
    0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F
};

static const int year_now[4]   = {2, 0, 2, 6};   // текущий год
static const int year_birth[4] = {2, 0, 0, 6};   // год рождения студента (BIRTH_YEAR = 2006)

int main(void)
{
    // Тактирование портов A, B и C
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_IOPBEN | RCC_APB2ENR_IOPCEN;

    GPIOA->CRL = 0x22222222;          // PA0–PA7: выходы push-pull, 2 МГц (сегменты)
    GPIOC->CRL &= ~0xFFFFU;
    GPIOC->CRL |=  0x2222U;           // PC0–PC3: выходы push-pull, 2 МГц (катоды)

    // PB0: вход с подтяжкой (MODE = 00, CNF = 10); ODR0 = 1 выбирает подтяжку к VDD
    GPIOB->CRL &= ~0xFU;
    GPIOB->CRL |=  0x8U;
    GPIOB->BSRR = 1U << 0;

    while (1) {
        // Состояние PB0 читается один раз за цикл, чтобы число не менялось посреди цикла разрядов
        const int *number = (GPIOB->IDR & 1U) ? year_now : year_birth;

        for (int pos = 0; pos < 4; pos++) {
            GPIOA->ODR = digit_code[number[pos]];
            GPIOC->BSRR = 0x000F;
            GPIOC->BRR = (1 << pos);
            delay(2);
        }
    }
}

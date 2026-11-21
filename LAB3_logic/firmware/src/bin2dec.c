/*
 * Лабораторная работа № 3, задание 5. Генераторы S1–S4 задают двоичное число (S1 — младший разряд),
 * программа показывает его десятичный вид 00…15 на двух разрядах индикатора (динамическая индикация).
 * Подключение — по примеру кода из методички: сегменты a–g — PA0–PA6; S1–S4 — PB8–PB11 (вход с подтяжкой
 * вверх); катоды — PC0 и PC1, активный уровень катода «0». Какой катод у десятков: записи в BSRR/BRR в примере
 * методички включают десятки на PC0 (комментарии там говорят обратное); на модуле индикации PC0 — левый разряд
 * (так же, как в ЛР № 2), поэтому десятки — PC0, единицы — PC1. Если число на стенде читается зеркально,
 * достаточно поменять значения CATH_TENS и CATH_ONES.
 * Полярность входов. Генератор логических уровней сам выдаёт «0» (GND) или «1» (+3,3 В), поэтому активна
 * единица, и значение равно считанному коду (ACTIVE_LOW = 0). Если вместо генераторов стоят кнопки на GND
 * (как в примере методички: нажатие даёт «0»), код нужно инвертировать — сборка с -DACTIVE_LOW=1.
 * Задержка между разрядами отмеряется SysTick (HSI 8 МГц, 1 мс), а не пустым циклом.
 */
#include "stm32f1xx.h"

#ifndef ACTIVE_LOW
#define ACTIVE_LOW 0
#endif
#define HOLD_MS    2U                 // время удержания разряда: цикл 4 мс, 250 Гц
#define CATH_TENS  (1U << 0)          // PC0 — десятки (левый разряд)
#define CATH_ONES  (1U << 1)          // PC1 — единицы (правый разряд)

static const uint8_t digit_code[10] = {   // общий катод: бит 0 = a … бит 6 = g
    0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F
};

/* Ожидание n тиков SysTick по 1 мс; чтение CTRL сбрасывает COUNTFLAG. */
static void wait_ms(uint32_t n)
{
    while (n--) {
        while ((SysTick->CTRL & SysTick_CTRL_COUNTFLAG_Msk) == 0U);
    }
}

/* Один разряд: погасить оба, подать код на сегменты, включить нужный катод, выдержать HOLD_MS. */
static void show(uint8_t code, uint32_t cathode)
{
    GPIOC->BSRR = CATH_TENS | CATH_ONES;
    GPIOA->ODR  = code;
    GPIOC->BRR  = cathode;
    wait_ms(HOLD_MS);
}

int main(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_IOPBEN | RCC_APB2ENR_IOPCEN;

    GPIOA->CRL = 0x22222222;                  // PA0–PA7: выходы push-pull, 2 МГц (сегменты)
    GPIOC->BSRR = CATH_TENS | CATH_ONES;      // катоды в «1» до перевода выводов в режим выхода: разряды погашены
    GPIOC->CRL &= ~0xFFU;
    GPIOC->CRL |=  0x22U;                     // PC0, PC1: выходы push-pull, 2 МГц (катоды)

    GPIOB->CRH &= ~0xFFFFU;
    GPIOB->CRH |=  0x8888U;                   // PB8–PB11: CNF = 10, MODE = 00 — вход с подтяжкой
    GPIOB->ODR |=  (0xFU << 8);               // ODR8–ODR11 = 1: подтяжка вверх

    SysTick->LOAD = 8000U - 1U;               // 8 МГц / 8000 = 1 кГц
    SysTick->VAL  = 0U;
    SysTick->CTRL = SysTick_CTRL_CLKSOURCE_Msk | SysTick_CTRL_ENABLE_Msk;   // от HCLK, без прерывания

    while (1) {
        uint8_t value = (GPIOB->IDR >> 8) & 0x0FU;     // S4..S1 -> биты 3..0
#if ACTIVE_LOW
        value = ~value & 0x0FU;                         // кнопки на GND: нажатие = «0»
#endif
        show(digit_code[value / 10U], CATH_TENS);       // десятки: 0 или 1
        show(digit_code[value % 10U], CATH_ONES);       // единицы
    }
}

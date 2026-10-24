/*
 * Лабораторная работа № 2, задание 5.3. Счётчик секунд ММ.СС на четырёх разрядах: 00.00 … 99.59.
 * Точка после второго разряда. Время отсчитывает SysTick: HSI 8 МГц, LOAD = 8000 - 1, период 1 мс;
 * COUNTFLAG опрашивается без прерываний. Каждый разряд удерживается 2 мс (два тика), поэтому
 * время индикации и время счёта берутся из одного источника и секунда получается точной.
 */
#include "stm32f1xx.h"

#define SEG_DP     0x80U     // PA7 — сегмент dp
#define DOT_POS    1         // точка после второго разряда
#define HOLD_MS    2U        // время удержания одного разряда
#define MAX_TIME   6000U     // 100 минут: после 99.59 счёт начинается с 00.00
#ifndef START_SECONDS
#define START_SECONDS 0U     // начальное значение (для проверки переносов задаётся при сборке)
#endif

static const uint8_t digit_code[10] = {
    0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F
};

/* Ожидание n тиков SysTick по 1 мс; чтение CTRL сбрасывает COUNTFLAG. */
static void wait_ms(uint32_t n)
{
    while (n--) {
        while ((SysTick->CTRL & SysTick_CTRL_COUNTFLAG_Msk) == 0U);
    }
}

int main(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_IOPCEN;

    GPIOA->CRL = 0x22222222;          // PA0–PA7: выходы push-pull, 2 МГц
    GPIOC->CRL &= ~0xFFFFU;
    GPIOC->CRL |=  0x2222U;           // PC0–PC3: выходы push-pull, 2 МГц

    SysTick->LOAD = 8000U - 1U;       // 8 МГц / 8000 = 1 кГц
    SysTick->VAL  = 0U;
    SysTick->CTRL = SysTick_CTRL_CLKSOURCE_Msk | SysTick_CTRL_ENABLE_Msk;   // от HCLK, без прерывания

    uint32_t seconds = START_SECONDS; // прошедшее время, с
    uint32_t ms = 0U;                 // миллисекунды внутри текущей секунды

    while (1) {
        uint32_t min = seconds / 60U;
        uint32_t sec = seconds % 60U;
        int number[4] = {(int)(min / 10U), (int)(min % 10U), (int)(sec / 10U), (int)(sec % 10U)};

        for (int pos = 0; pos < 4; pos++) {
            uint32_t code = digit_code[number[pos]];
            if (pos == DOT_POS) {
                code |= SEG_DP;
            }
            GPIOA->ODR = code;
            GPIOC->BSRR = 0x000F;
            GPIOC->BRR = (1 << pos);

            wait_ms(HOLD_MS);
            ms += HOLD_MS;
            if (ms >= 1000U) {        // прошла секунда
                ms -= 1000U;
                if (++seconds >= MAX_TIME) {
                    seconds = 0U;
                }
            }
        }
    }
}

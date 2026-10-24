/*
 * Лабораторная работа № 2, задание 5.2. Десятичная точка (сегмент dp, PA7) в одном из разрядов.
 * Точка включается в разряде DOT_POS (нумерация с 0): DOT_POS = 1 даёт «20.26».
 */
#include "stm32f1xx.h"

/* Число проходов пустого цикла на одну единицу задержки: delay(2) занимает около 2 мс (1 такт на команду, 8 МГц). */
#define DELAY_K 888U

#ifndef DOT_POS
#define DOT_POS 1          // точка после второго разряда
#endif
#define SEG_DP  0x80U      // PA7 — сегмент dp

void delay(volatile uint32_t t)
{
    for (volatile uint32_t i = 0; i < t * DELAY_K; i++);
}

static const uint8_t digit_code[10] = {
    0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F
};

static const int number[4] = {2, 0, 2, 6};

int main(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_IOPCEN;

    GPIOA->CRL = 0x22222222;          // PA0–PA7: выходы push-pull, 2 МГц
    GPIOC->CRL &= ~0xFFFFU;
    GPIOC->CRL |=  0x2222U;           // PC0–PC3: выходы push-pull, 2 МГц

    while (1) {
        for (int pos = 0; pos < 4; pos++) {
            uint32_t code = digit_code[number[pos]];
            if (pos == DOT_POS) {
                code |= SEG_DP;       // добавляем точку только в выбранном разряде
            }
            GPIOA->ODR = code;
            GPIOC->BSRR = 0x000F;
            GPIOC->BRR = (1 << pos);
            delay(2);
        }
    }
}

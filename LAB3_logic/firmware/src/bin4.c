/*
 * Лабораторная работа № 3, задание для самостоятельной работы 4. Четыре разряда индикатора показывают
 * состояние S4..S1 цифрами 0 и 1 (слева направо S4 S3 S2 S1), например «0101» при S4 = 0, S3 = 1, S2 = 0, S1 = 1.
 * Подключение как в bin2dec.c, но используются все четыре катода: PC0 — левый разряд (S4) … PC3 — правый (S1),
 * порядок слева направо тот же, что в ЛР № 2 и bin2dec.c. Разряды мультиплексируются по 2 мс, цикл 8 мс (125 Гц),
 * время — SysTick.
 */
#include "stm32f1xx.h"

#ifndef ACTIVE_LOW
#define ACTIVE_LOW 0
#endif
#define HOLD_MS 2U
#define CATH(i) (1U << (3U - (i)))    // катод разряда, показывающего бит i (S1 = бит 0): PC(3 - i), S1 — крайний правый
#define CATH_ALL 0x0FU

static const uint8_t digit_code[10] = {
    0x3F, 0x06, 0x5B, 0x4F, 0x66, 0x6D, 0x7D, 0x07, 0x7F, 0x6F
};

static void wait_ms(uint32_t n)
{
    while (n--) {
        while ((SysTick->CTRL & SysTick_CTRL_COUNTFLAG_Msk) == 0U);
    }
}

int main(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN | RCC_APB2ENR_IOPBEN | RCC_APB2ENR_IOPCEN;

    GPIOA->CRL = 0x22222222;                  // PA0–PA7: сегменты
    GPIOC->BSRR = CATH_ALL;                   // все катоды в «1»: разряды погашены
    GPIOC->CRL &= ~0xFFFFU;
    GPIOC->CRL |=  0x2222U;                   // PC0–PC3: выходы push-pull
    GPIOB->CRH &= ~0xFFFFU;
    GPIOB->CRH |=  0x8888U;                   // PB8–PB11: входы с подтяжкой
    GPIOB->ODR |=  (0xFU << 8);

    SysTick->LOAD = 8000U - 1U;
    SysTick->VAL  = 0U;
    SysTick->CTRL = SysTick_CTRL_CLKSOURCE_Msk | SysTick_CTRL_ENABLE_Msk;

    while (1) {
        uint32_t value = (GPIOB->IDR >> 8) & 0x0FU;    // S4..S1 -> биты 3..0
#if ACTIVE_LOW
        value = ~value & 0x0FU;
#endif
        for (uint32_t i = 0U; i < 4U; i++) {
            GPIOC->BSRR = CATH_ALL;                    // погасить все разряды
            GPIOA->ODR  = digit_code[(value >> i) & 1U];   // бит i -> цифра 0 или 1
            GPIOC->BRR  = CATH(i);                     // включить разряд i
            wait_ms(HOLD_MS);
        }
    }
}

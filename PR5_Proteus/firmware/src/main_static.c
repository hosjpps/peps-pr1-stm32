/*
 * ПР № 5. Листинг 9.13: вывод цифры на семисегментный индикатор
 * с общим катодом, STM32F103C8. Сегменты a..g, dp -> PA0..PA7.
 * Цифра задаётся макросом STATIC_DIGIT (по умолчанию 5).
 */
#include "stm32f10x.h"
#include <stdint.h>

#define DISPLAY_COMMON_ANODE 0U
#ifndef STATIC_DIGIT
#define STATIC_DIGIT 5U
#endif

static const uint8_t segment_code_cc[10] = {
    0x3FU, 0x06U, 0x5BU, 0x4FU, 0x66U,
    0x6DU, 0x7DU, 0x07U, 0x7FU, 0x6FU
};

static void Display_Init(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN;
    /* PA0-PA7: выход push-pull, частота до 2 МГц. */
    GPIOA->CRL = 0x22222222U;
    /* Начальное состояние всех линий - низкий уровень. */
    GPIOA->BSRR = 0x00FF0000U;
}

static void Display_WriteCode(uint8_t code)
{
    uint32_t set_mask = (uint32_t)code;
    uint32_t reset_mask = ((uint32_t)(~code) & 0xFFU) << 16;
    GPIOA->BSRR = reset_mask | set_mask;
}

static void Display_Digit(uint8_t digit)
{
    uint8_t code = 0U;
    if (digit < 10U) {
        code = segment_code_cc[digit];
    }
#if DISPLAY_COMMON_ANODE
    code = (uint8_t)(~code);
#endif
    Display_WriteCode(code);
}

int main(void)
{
    Display_Init();
    Display_Digit(STATIC_DIGIT);
    while (1) {
        /* Статическая индикация не требует повторной записи. */
    }
}

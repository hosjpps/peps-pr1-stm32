/*
 * ПР № 5. Листинг 9.14: вывод цифры на семисегментный индикатор
 * с общим катодом, ATmega32 (8 МГц, VCC и AVCC = 5 В).
 * Сегменты a..g, dp -> PA0..PA7. Цифра задаётся макросом
 * STATIC_DIGIT (по умолчанию 5).
 * Программа не компилировалась avr-gcc и не запускалась (на
 * компьютере нет avr-gcc и модели ATmega32).
 */
#include <avr/io.h>
#include <stdint.h>

#define DISPLAY_COMMON_ANODE 0U
#ifndef STATIC_DIGIT
#define STATIC_DIGIT 5U
#endif

static const uint8_t segment_code_cc[10] = {
    0x3FU, 0x06U, 0x5BU, 0x4FU, 0x66U,
    0x6DU, 0x7DU, 0x07U, 0x7FU, 0x6FU
};

static void Display_Digit(uint8_t digit)
{
    uint8_t code = 0U;
    if (digit < 10U) {
        code = segment_code_cc[digit];
    }
#if DISPLAY_COMMON_ANODE
    code = (uint8_t)(~code);
#endif
    PORTA = code;
}

int main(void)
{
    DDRA = 0xFFU;                          /* PA0-PA7 - выходы */
    PORTA = 0x00U;
    Display_Digit(STATIC_DIGIT);
    while (1) {
        /* Статическая индикация не требует повторной записи. */
    }
}

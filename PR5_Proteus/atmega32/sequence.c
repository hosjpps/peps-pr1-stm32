/*
 * ПР № 5, индивидуальная часть (вариант 5, таблица 9.26), ATmega32, 8 МГц.
 * Цифры 3-1-4-1, порядок прямой, T_симв = 450 мс, индикатор на PA0-PA7.
 * Событие смены символа формирует Timer1 в режиме CTC (TOP = OCR1A),
 * предделитель 64:
 *   f_счёта = 8 000 000 / 64 = 125 000 Гц,
 *   T = (OCR1A + 1) * 64 / 8 000 000,
 *   OCR1A = 0,450 с * 125 000 Гц - 1 = 56249.
 * ISR(TIMER1_COMPA_vect) только ставит флаг display_event, вывод
 * выполняется в основном цикле.
 * Программа не компилировалась avr-gcc и не запускалась (на
 * компьютере нет avr-gcc и модели ATmega32).
 */
#ifndef F_CPU
#define F_CPU 8000000UL
#endif
#include <avr/io.h>
#include <avr/interrupt.h>
#include <stdint.h>

#define DISPLAY_COMMON_ANODE 0U
#define TIMER1_OCR_450MS     56249U   /* 450 мс: 8 МГц, предделитель 64 */

static const uint8_t segment_code_cc[10] = {
    0x3FU, 0x06U, 0x5BU, 0x4FU, 0x66U,
    0x6DU, 0x7DU, 0x07U, 0x7FU, 0x6FU
};

static const uint8_t sequence[4] = {3U, 1U, 4U, 1U};
static uint8_t index = 0U;
static volatile uint8_t display_event = 0U;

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

static void Timer1_Init(void)
{
    TCCR1A = 0U;                           /* выводы OC1A/OC1B не заняты */
    TCCR1B = (1U << WGM12);                /* CTC, TOP = OCR1A, стоп */
    OCR1A = TIMER1_OCR_450MS;
    TCNT1 = 0U;
    TIFR = (1U << OCF1A);                  /* сброс флага: запись 1 */
    TIMSK |= (1U << OCIE1A);               /* прерывание по совп. A */
    TCCR1B |= (1U << CS11) | (1U << CS10); /* предделитель 64, пуск */
}

ISR(TIMER1_COMPA_vect)
{
    display_event = 1U;
}

int main(void)
{
    DDRA = 0xFFU;
    PORTA = 0x00U;
    Timer1_Init();
    sei();

    while (1) {
        if (display_event != 0U) {
            display_event = 0U;
            Display_Digit(sequence[index]);
            index++;
            if (index >= 4U) {
                index = 0U;
            }
        }
    }
}

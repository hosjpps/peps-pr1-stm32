#include <avr/io.h>
#include <avr/interrupt.h>
#include <stdint.h>

/* Значения по умолчанию можно переопределить ключом компилятора (-DTEST_CODE=95U); сам текст программы –
   листинг 9.18 без изменений. Вариант 5: RUN_RAMP = 1, STEP_MS = 1. */
#ifndef RUN_RAMP
#define RUN_RAMP   0U
#endif
#ifndef TEST_CODE
#define TEST_CODE  128U
#endif
#ifndef STEP_MS
#define STEP_MS    1U
#endif

static volatile uint8_t dac_code = 0U;

static void R2R_Init(void)
{
    DDRB = 0xFFU;             /* PB0–PB7: выходы D0–D7. */
    PORTB = 0x00U;
}

static void R2R_Write(uint8_t code)
{
    PORTB = code;
}

static void Timer1_Ramp_Init(uint16_t step_ms)
{
    uint32_t counts;
    if (step_ms == 0U) step_ms = 1U;
    counts = 125UL * (uint32_t)step_ms;  /* 8 МГц / 64 = 125 кГц. */
    TCCR1A = 0U;
    TCCR1B = 0U;
    TCNT1 = 0U;
    OCR1A = (uint16_t)(counts - 1UL);
    TIFR |= (1U << OCF1A);
    TIMSK |= (1U << OCIE1A);
    TCCR1B = (1U << WGM12) | (1U << CS11) | (1U << CS10);
}

ISR(TIMER1_COMPA_vect)
{
    dac_code++;
    R2R_Write(dac_code);
}

int main(void)
{
    R2R_Init();
    if (RUN_RAMP != 0U) {
        dac_code = 0U;
        R2R_Write(dac_code);
        Timer1_Ramp_Init(STEP_MS);
        sei();
    } else {
        R2R_Write((uint8_t)TEST_CODE);
    }
    while (1) { }
}

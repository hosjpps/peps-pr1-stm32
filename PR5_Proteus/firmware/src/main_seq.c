/*
 * ПР № 5, индивидуальная часть (вариант 5, таблица 9.26), STM32F103C8.
 * Цифры 3-1-4-1, порядок прямой, T_симв = 450 мс, индикатор на PA0-PA7.
 * Событие смены символа формирует TIM2: HSI 8 МГц, PSC = 7999
 * (1 отсчёт = 1 мс), ARR = 449. Обработчик только ставит флаг
 * display_event, вывод выполняется в основном цикле.
 */
#include "stm32f10x.h"
#include <stdint.h>

#define DISPLAY_COMMON_ANODE 0U
#define SYMBOL_PERIOD_MS     450U      /* T_симв варианта 5 */
#define CLOCK_TIMEOUT        1000000U

static const uint8_t segment_code_cc[10] = {
    0x3FU, 0x06U, 0x5BU, 0x4FU, 0x66U,
    0x6DU, 0x7DU, 0x07U, 0x7FU, 0x6FU
};

static const uint8_t sequence[4] = {3U, 1U, 4U, 1U};
static uint8_t index = 0U;
static volatile uint8_t display_event = 0U;

static uint8_t Clock_Init_HSI8MHz(void)
{
    uint32_t timeout = CLOCK_TIMEOUT;

    RCC->CR |= RCC_CR_HSION;
    while ((RCC->CR & RCC_CR_HSIRDY) == 0U) {
        if (--timeout == 0U) return 0U;
    }
    RCC->CFGR &= ~RCC_CFGR_SW;
    timeout = CLOCK_TIMEOUT;
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_HSI) {
        if (--timeout == 0U) return 0U;
    }
    RCC->CFGR &= ~(RCC_CFGR_HPRE | RCC_CFGR_PPRE1 | RCC_CFGR_PPRE2);
    RCC->CR &= ~(RCC_CR_CSSON | RCC_CR_PLLON | RCC_CR_HSEON);
    return 1U;
}

static void Display_Init(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN;
    GPIOA->CRL = 0x22222222U;              /* PA0-PA7: выходы push-pull */
    GPIOA->BSRR = 0x00FF0000U;             /* все сегменты выключены */
}

static void Display_WriteCode(uint8_t code)
{
    uint32_t set_mask = (uint32_t)code;
    uint32_t reset_mask = ((uint32_t)(~code) & 0xFFU) << 16;
    GPIOA->BSRR = reset_mask | set_mask;   /* одна запись - все 8 линий */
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

static void Timer_Init(uint32_t period_ms)
{
    RCC->APB1ENR |= RCC_APB1ENR_TIM2EN;
    TIM2->CR1 = 0U;
    TIM2->PSC = 7999U;                     /* 8 МГц / 8000 = 1 кГц */
    TIM2->ARR = (uint16_t)(period_ms - 1U);
    TIM2->CNT = 0U;
    TIM2->EGR = TIM_EGR_UG;                /* загрузка PSC и ARR */
    TIM2->SR = 0U;                         /* очистка UIF после UG */
    TIM2->DIER |= TIM_DIER_UIE;
    NVIC_ClearPendingIRQ(TIM2_IRQn);
    NVIC_SetPriority(TIM2_IRQn, 2U);
    NVIC_EnableIRQ(TIM2_IRQn);
    TIM2->CR1 |= TIM_CR1_CEN;
}

void TIM2_IRQHandler(void)
{
    if ((TIM2->SR & TIM_SR_UIF) != 0U) {
        TIM2->SR = (uint16_t)~TIM_SR_UIF;  /* UIF: запись нуля */
        display_event = 1U;
    }
}

int main(void)
{
    if (!Clock_Init_HSI8MHz()) while (1) { }
    Display_Init();
    Timer_Init(SYMBOL_PERIOD_MS);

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

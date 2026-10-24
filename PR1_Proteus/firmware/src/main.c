/*
 * Практическая работа № 1. Схема ввода-вывода в Proteus.
 * Вариант А (STM32F1), индивидуальный вариант 5:
 *   PA8 — вход от переключателя SW-SPDT (порт GPIOA, регистр CRH);
 *   PA9 — выход на светодиод через резистор 220 Ом (порт GPIOA, регистр CRH).
 * Логика: на PA8 логическая 1 -> светодиод горит, логический 0 -> погашен
 * (активный высокий уровень: анод через резистор к PA9, катод на GND).
 */
#include "stm32f10x.h"

#ifndef SET_BIT
#define SET_BIT(REG, BIT)     ((REG) |= (BIT))
#endif

#ifndef CLEAR_BIT
#define CLEAR_BIT(REG, BIT)   ((REG) &= ~(BIT))
#endif

#ifndef READ_BIT
#define READ_BIT(REG, BIT)    ((REG) & (BIT))
#endif

#ifndef MODIFY_REG
#define MODIFY_REG(REG, CLEARMASK, SETMASK) \
    do {                                     \
        CLEAR_BIT((REG), (CLEARMASK));       \
        SET_BIT((REG), (SETMASK));           \
    } while (0)
#endif

int main(void)
{
    /* Тактирование порта GPIOA: без него запись в CRH/BSRR игнорируется. */
    SET_BIT(RCC->APB2ENR, RCC_APB2ENR_IOPAEN);

    /*
     * PA8 — плавающий цифровой вход: MODE8 = 00, CNF8 = 01.
     * Подтяжка не нужна: SW-SPDT всегда явно подаёт на вход VDD или GND.
     */
    MODIFY_REG(GPIOA->CRH,
               GPIO_CRH_MODE8 | GPIO_CRH_CNF8,
               GPIO_CRH_CNF8_0);

    /* PA9 — выход push-pull 2 МГц: MODE9 = 10, CNF9 = 00. */
    MODIFY_REG(GPIOA->CRH,
               GPIO_CRH_MODE9 | GPIO_CRH_CNF9,
               GPIO_CRH_MODE9_1);

    /* Исходное состояние — светодиод погашен. */
    GPIOA->BSRR = GPIO_BSRR_BR9;

    while (1)
    {
        /* BSRR атомарно ставит/сбрасывает один вывод без чтения ODR. */
        if (READ_BIT(GPIOA->IDR, GPIO_IDR_IDR8) != 0U)
        {
            GPIOA->BSRR = GPIO_BSRR_BS9;
        }
        else
        {
            GPIOA->BSRR = GPIO_BSRR_BR9;
        }
    }
}

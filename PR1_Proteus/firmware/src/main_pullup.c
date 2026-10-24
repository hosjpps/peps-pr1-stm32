/*
 * Практическая работа № 1. Дополнительное задание:
 * сравнение плавающего входа и входа с подтягивающим резистором.
 *
 * Схема (как в базовой схеме преподавателя): кнопка BUTTON без фиксации
 * замыкает PA8 на GND, светодиод через резистор 220 Ом на PA9.
 * Кнопка при отпускании оставляет вход неподключённым, поэтому PA8
 * настроен как вход с внутренней подтяжкой к VDD (~40 кОм).
 *
 * Логика инверсная по входу: кнопка отпущена -> PA8 = 1 -> светодиод погашен;
 * кнопка нажата -> PA8 = 0 -> светодиод горит.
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
    SET_BIT(RCC->APB2ENR, RCC_APB2ENR_IOPAEN);

    /*
     * PA8 — вход с подтяжкой: MODE8 = 00, CNF8 = 10.
     * Направление подтяжки на STM32F1 задаёт бит ODR8: 1 — к VDD, 0 — к GND.
     */
    MODIFY_REG(GPIOA->CRH,
               GPIO_CRH_MODE8 | GPIO_CRH_CNF8,
               GPIO_CRH_CNF8_1);
    GPIOA->BSRR = GPIO_BSRR_BS8;

    /* PA9 — выход push-pull 2 МГц: MODE9 = 10, CNF9 = 00. */
    MODIFY_REG(GPIOA->CRH,
               GPIO_CRH_MODE9 | GPIO_CRH_CNF9,
               GPIO_CRH_MODE9_1);
    GPIOA->BSRR = GPIO_BSRR_BR9;

    while (1)
    {
        if (READ_BIT(GPIOA->IDR, GPIO_IDR_IDR8) == 0U)
        {
            GPIOA->BSRR = GPIO_BSRR_BS9;
        }
        else
        {
            GPIOA->BSRR = GPIO_BSRR_BR9;
        }
    }
}

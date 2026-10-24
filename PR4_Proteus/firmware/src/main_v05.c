/*
 * Практическая работа № 4. STM32F103C8: USART1, индивидуальный вариант 5 (таблица 9.13):
 * 38400 бит/с, приём опросом, команда LED = 'E'; диагностика - PA9 настроен как обычный GPIO.
 * Программа - листинг 9.5 методических указаний с BAUD = 38400 и командой 'E'. Формат 8N1, строка запуска
 * PR4-05, эхо, символ 'E' переключает светодиод PA1. HSI 8 МГц без PLL (PCLK2 = 8 МГц), PA9 = TX, PA10 = RX.
 * Сборка PR4_STM32_V05_DIAG (-DDIAG_PA9_GPIO) вносит диагностическое изменение варианта.
 */
#include "stm32f1xx.h"

#define PCLK2_HZ 8000000UL
#define BAUD     38400UL
#define USART1_BRR_VALUE ((PCLK2_HZ + BAUD / 2UL) / BAUD)

static void Clock_Init_HSI8MHz(void)
{
    uint32_t timeout = 1000000UL;
    RCC->CR |= RCC_CR_HSION;
    while (!(RCC->CR & RCC_CR_HSIRDY) && timeout--) { }
    RCC->CFGR &= ~RCC_CFGR_SW;
    while ((RCC->CFGR & RCC_CFGR_SWS) != RCC_CFGR_SWS_HSI) { }
}

static void GPIO_Init(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_IOPAEN;
    GPIOA->CRL &= ~(GPIO_CRL_MODE1 | GPIO_CRL_CNF1);
    GPIOA->CRL |= GPIO_CRL_MODE1_1;
    GPIOA->CRH &= ~(GPIO_CRH_MODE9 | GPIO_CRH_CNF9);
    GPIOA->CRH |= (GPIO_CRH_MODE9_1 | GPIO_CRH_CNF9_1);
    GPIOA->CRH &= ~(GPIO_CRH_MODE10 | GPIO_CRH_CNF10);
    GPIOA->CRH |= GPIO_CRH_CNF10_0;
    GPIOA->ODR &= ~GPIO_ODR_ODR1;
}

static void USART1_Init(void)
{
    RCC->APB2ENR |= RCC_APB2ENR_USART1EN;
    USART1->CR1 = 0U; USART1->CR2 = 0U; USART1->CR3 = 0U;
    USART1->BRR = (uint16_t)USART1_BRR_VALUE;
    USART1->CR1 |= (USART_CR1_TE | USART_CR1_RE | USART_CR1_UE);
}

#ifdef DIAG_PA9_GPIO
/* Диагностика: PA9 - обычный выход GPIO (MODE9 = 10, CNF9 = 00), USART1_TX на вывод не подключён. */
static void Diag_PA9_AsGpio(void)
{
    GPIOA->CRH &= ~(GPIO_CRH_MODE9 | GPIO_CRH_CNF9);
    GPIOA->CRH |= GPIO_CRH_MODE9_1;
}
#endif

static void USART1_SendChar(uint8_t data)
{
    while (!(USART1->SR & USART_SR_TXE)) { }
    USART1->DR = data;
}

static void USART1_SendString(const char *text)
{
    while (*text != '\0') USART1_SendChar((uint8_t)*text++);
}

static uint8_t USART1_Receive(uint8_t *data)
{
    uint32_t status;
    while (!(USART1->SR & USART_SR_RXNE)) { }
    status = USART1->SR;
    *data = (uint8_t)USART1->DR;
    return (status & (USART_SR_ORE | USART_SR_NE | USART_SR_FE | USART_SR_PE)) == 0U;
}

static void LED_Toggle(void)
{
    if ((GPIOA->ODR & GPIO_ODR_ODR1)) GPIOA->ODR &= ~GPIO_ODR_ODR1;
    else GPIOA->ODR |= GPIO_ODR_ODR1;
}

int main(void)
{
    uint8_t data;
    Clock_Init_HSI8MHz(); GPIO_Init(); USART1_Init();
#ifdef DIAG_PA9_GPIO
    Diag_PA9_AsGpio();
#endif
    USART1_SendString("PR4-05 STM32 READY\r\n");
    while (1) {
        if (USART1_Receive(&data)) {
            USART1_SendChar(data);
            if (data == 'E') LED_Toggle();
        }
    }
}

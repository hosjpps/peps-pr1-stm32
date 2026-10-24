/*
 * Практическая работа № 4. STM32F103C8: USART1, приём по прерыванию (листинг 9.6), 38400 8N1, команда LED = 'E'.
 * Обработчик только кладёт байт в кольцевой буфер на 16 позиций; эхо и светодиод - в главном цикле.
 * Сборка PR4_STM32_IRQ_STALL (-DSTALL_LOOPS=...) задерживает чтение буфера главным циклом: так в
 * эмуляции проверяется переполнение (rx_overflow).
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

static void USART1_SendChar(uint8_t data)
{
    while (!(USART1->SR & USART_SR_TXE)) { }
    USART1->DR = data;
}

static void USART1_SendString(const char *text)
{
    while (*text != '\0') USART1_SendChar((uint8_t)*text++);
}

#define RX_BUF_SIZE 16U

static volatile uint8_t rx_buffer[RX_BUF_SIZE];
static volatile uint8_t rx_head;
static volatile uint8_t rx_tail;
static volatile uint8_t rx_overflow;
static volatile uint32_t rx_error_flags;

static void USART1_EnableRxInterrupt(void)
{
    volatile uint32_t dummy;
    dummy = USART1->SR; dummy = USART1->DR; (void)dummy;
    NVIC_ClearPendingIRQ(USART1_IRQn);
    NVIC_SetPriority(USART1_IRQn, 2U);
    USART1->CR1 |= USART_CR1_RXNEIE;
    NVIC_EnableIRQ(USART1_IRQn);
}

void USART1_IRQHandler(void)
{
    uint32_t status = USART1->SR;
    if (status & (USART_SR_RXNE | USART_SR_ORE | USART_SR_NE | USART_SR_FE | USART_SR_PE)) {
        uint8_t data = (uint8_t)USART1->DR;
        uint32_t errors = status & (USART_SR_ORE | USART_SR_NE | USART_SR_FE | USART_SR_PE);
        if (errors != 0U) rx_error_flags |= errors;
        else {
            uint8_t next = (uint8_t)((rx_head + 1U) & (RX_BUF_SIZE - 1U));
            if (next != rx_tail) { rx_buffer[rx_head] = data; rx_head = next; }
            else rx_overflow = 1U;
        }
    }
}

static uint8_t USART1_RxPop(uint8_t *data)
{
    if (rx_head == rx_tail) return 0U;
    *data = rx_buffer[rx_tail];
    rx_tail = (uint8_t)((rx_tail + 1U) & (RX_BUF_SIZE - 1U));
    return 1U;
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
    USART1_EnableRxInterrupt();
    USART1_SendString("PR4-05 STM32 READY\r\n");
#ifdef STALL_LOOPS
    { volatile uint32_t i; for (i = 0; i < STALL_LOOPS; i++) { } }
#endif
    while (1) {
        if (USART1_RxPop(&data)) {
            USART1_SendChar(data);
            if (data == 'E') LED_Toggle();
        }
    }
}

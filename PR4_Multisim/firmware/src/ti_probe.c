/* Вспомогательная программа для измерения в симуляторе: когда после записи
 * в SBUF (режим 0) устанавливается флаг TI. После записи идёт цепочка NOP
 * (по 1 машинному циклу); симулятор проходит её по шагам. */
#include <8051.h>

void main(void)
{
    SCON = 0x00;                /* режим 0 */
    SBUF = 0x55;                /* запуск передачи: 01010101b */
    __asm
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
        nop
    __endasm;
    while (1)
        ;
}

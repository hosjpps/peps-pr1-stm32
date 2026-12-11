# Программирование электронных приборов и систем — практики

Васин С.А., ЭФБО-17-24. Индивидуальный вариант 5, микроконтроллер STM32F103C8.

| Папка | Работа | Параметры варианта 5 |
|---|---|---|
| `PR1_Proteus/` | ПР1 «Создание микроконтроллерной схемы ввода-вывода» | вход PA8, выход PA9, регистр GPIOA->CRH |
| `PR2_Proteus/` | ПР2 «Подключение внешней памяти и периферии» — EEPROM 24LC64 и DS1307 по I²C | ячейка 0x0040, байт 0x78, регистр DS1307 — минуты (0x01) |
| `PR3_Proteus/` | ПР3 «Формирование интервалов таймером TIM2» | T1 = 90 мс, T2 = 45 мс, диагностика CEN = 0 |
| `PR4_Proteus/` | ПР4 «Последовательный обмен» — USART1 | 38400 бит/с, опрос, команда E, диагностика «PA9 как обычный GPIO» |
| `PR5_Proteus/` | ПР5 «Отображение информации в микроконтроллерных системах» — семисегментный индикатор, STM32F103C8 и ATmega32 | цифры 3-1-4-1, прямой порядок, 450 мс, диагностика «поменять линии a и g» |
| `PR6_Proteus/` | ПР6 «Цифро-аналоговое преобразование на матрице R–2R» — STM32F103C8 и ATmega32 | коды 95, 152, 226, шаг пилы 1 мс, диагностика «заменить один R на 2R» |
| `PR7_Proteus/` | ПР7 «Исследование аналого-цифрового преобразования» — ADC1 STM32F103C8, вывод через USART1 | канал PA4/ADC1_IN4, уровни 10; 50; 90 %, опрос, диагностика «терминал 4800» |
| `PR8_Proteus/` | ПР8 «Исследование широтно-импульсной модуляции» — TIM2_CH2 STM32F103C8 | 400 Гц, D1 = 30 %, D2 = 80 %, выход PA1, диагностика «инвертирующий режим» |
| `LAB2_7seg/` | ЛР2 «Порты ввода/вывода. Управление семисегментным индикатором» — STM32F100, PA0–PA7 сегменты, PC0–PC3 катоды, PB0 переключатель | статика, динамика 2026, переключение 2026 ↔ 2006, точка dp, счётчик ММ.СС |
| `LAB3_logic/` | ЛР3 «Генератор логических уровней» — STM32F100: вход с подтяжкой и плавающий вход, S1–S4 → десятичное число на индикаторе, задания 1–4 | — |
| `tools/` | построение схем и отчётов | |

## Состав

- `firmware/src/` — программы на Си, `firmware/build/*.hex` — файлы прошивки.
- `schematic/` — принципиальная схема (`draw.py` строит рисунок и сверяет соединения со списком цепей).
- `PR1_Proteus/wokwi/` — модель для симулятора Wokwi и результаты моделирования.

Заголовок `stm32f10x.h` в CooCox CoIDE подключается компонентом CMSIS BOOT. Для сборки вне CoIDE используется официальный CMSIS от ST (`firmware/cmsis/`) через обёртку `firmware/compat/stm32f10x.h` — имена регистров и битов те же.

## Моделирование

Proteus работает только под Windows, поэтому ПР1 смоделирована в [Wokwi](https://wokwi.com) (плата Blue Pill, STM32F103C8) с тем же `.hex`, который указывается в Proteus в поле Program File:

1. Открыть Blue Pill-проект Wokwi, например https://wokwi.com/projects/374772127111874561.
2. Вставить `PR1_Proteus/wokwi/diagram.json` (или `diagram_pullup.json` для доп. задания) во вкладку diagram.json.
3. F1 → «Upload Firmware and Start Simulation…» → `PR1_Proteus/firmware/build/PR1_STM32_GPIO_IO.hex` (или `…_PULLUP.hex`).

## Сборка и проверка

Нужны: arm-none-eabi-gcc, Python 3 с python-docx, Pillow и matplotlib, `uv`.

```sh
# ПР1: прошивки + проверка на эмуляторе ядра Cortex-M3, схема
cd PR1_Proteus/firmware && make && uv run --with unicorn --with pyelftools python emulate_gpio.py
cd ../schematic && python3 draw.py
# ПР2: I²C — эмуляция прошивки с моделями шины, временные диаграммы, схема
cd PR2_Proteus/firmware && make && uv run --with unicorn --with pyelftools --with matplotlib python emulate_i2c.py \
  && uv run --with matplotlib python plot_i2c.py
cd ../schematic && python3 draw.py
# ПР3: TIM2 — эмуляция (прерывание выполняется реальным кодом), диаграммы, схема
cd PR3_Proteus/firmware && make && uv run --with unicorn --with pyelftools python emulate_tim2.py \
  && uv run --with matplotlib python plot_tim2.py && cd ../schematic && python3 draw.py
# ПР4: USART1 — эмуляция USART и терминала, диаграммы, схема
cd PR4_Proteus/firmware && make && uv run --with unicorn --with pyelftools python emulate_usart.py \
  && uv run --with matplotlib python plot_usart.py && cd ../schematic && python3 draw.py
```

Скрипты схем завершаются с ошибкой, если соединения не совпали с заданными.

ЛР2:

```sh
cd LAB2_7seg/firmware && make && uv run --with unicorn --with pyelftools python emulate_7seg.py \
  && uv run --with matplotlib python plot_7seg.py && cd ../schematic && python3 draw.py
```

ПР5, ПР6, ЛР3 (программы для ATmega32 в `PR5_Proteus/atmega32/` и `PR6_Proteus/atmega32/` проверены расчётом, avr-gcc не использовался):

```sh
cd PR5_Proteus/firmware && make && uv run --with unicorn --with pyelftools --with matplotlib python emulate_display.py
cd PR6_Proteus/firmware && make && uv run --with unicorn --with pyelftools --with numpy python emulate_dac.py
cd LAB3_logic/firmware && make && uv run --with unicorn --with pyelftools python emulate_lab3.py
cd PR7_Proteus/firmware && make && uv run --with unicorn --with pyelftools --with numpy python emulate_adc.py
cd PR8_Proteus/firmware && make && uv run --with unicorn --with pyelftools python emulate_pwm.py
```

# Прошивки ПР8 (ШИМ TIM2_CH2 на PA1, STM32F103C8): make -> build/*.hex и build/*.elf
# Общая часть: 1000 Гц, 25/50/75 %; вариант 5: 400 Гц, D1 = 30 %, D2 = 80 %;
# диагностика: 400 Гц, 80 %, инверсия выхода (CC2P = 1); восстановление — сборка без инверсии.
CC      = arm-none-eabi-gcc
OBJCOPY = arm-none-eabi-objcopy
SIZE    = arm-none-eabi-size
CFLAGS  = -mcpu=cortex-m3 -mthumb -O0 -g -Wall -Wextra -std=c11 -DSTM32F103xB -Icompat -Icmsis
LDFLAGS = -mcpu=cortex-m3 -mthumb -TSTM32F103C8_FLASH.ld --specs=nano.specs --specs=nosys.specs -Wl,--gc-sections
COMMON  = cmsis/startup_stm32f103xb.s cmsis/system_stm32f1xx.c

# имя:частота:заполнение:инверсия
CASES = common_1000Hz_25:1000:25:0 common_1000Hz_50:1000:50:0 common_1000Hz_75:1000:75:0 \
        v05_400Hz_30:400:30:0 v05_400Hz_80:400:80:0 \
        diag_inv_400Hz_80:400:80:1 diag_restored_400Hz_80:400:80:0
NAMES = $(foreach c,$(CASES),$(word 1,$(subst :, ,$(c))))
TARGETS = $(foreach n,$(NAMES),build/PR8_$(n).hex)

.SECONDARY:
all: $(TARGETS)

define RULE
build/PR8_$(word 1,$(subst :, ,$(1))).elf: src/main.c $(COMMON)
	@mkdir -p build; $(CC) $(CFLAGS) -DPWM_FREQUENCY_HZ=$(word 2,$(subst :, ,$(1)))UL -DPWM_DUTY_PERCENT=$(word 3,$(subst :, ,$(1)))U -DPWM_INVERT=$(word 4,$(subst :, ,$(1)))U $(LDFLAGS) $$^ -o $$@
endef
$(foreach c,$(CASES),$(eval $(call RULE,$(c))))

build/%.hex: build/%.elf
	$(OBJCOPY) -O ihex $< $@
	@$(SIZE) $< | tail -1

clean:
	rm -rf build
.PHONY: all clean

# runner_el0：EL0 执行与现场采集程序
#   make                       生成 runner_el0（默认 -O2 -g）
#   make CFLAGS="-O0 -g"       换编译选项
#   make clean
CC       ?= cc
CFLAGS   ?= -O2 -g -Wall -Wextra -std=gnu11
CPPFLAGS += -I../common

all: runner_el0

runner_el0: runner_el0.c trampoline.S ../common/testcase.h
	$(CC) $(CFLAGS) $(CPPFLAGS) -o $@ runner_el0.c trampoline.S

clean:
	rm -f runner_el0

.PHONY: all clean

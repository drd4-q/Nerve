CC ?= cc
CFLAGS ?= -O2 -Wall -Wextra -Wpedantic
CPPFLAGS += -Isrc
CORE = $(filter-out src/main.c,$(wildcard src/*.c))
HEADERS = $(wildcard src/*.h)
nerve: src/main.c $(CORE) $(HEADERS)
	$(CC) $(CPPFLAGS) $(CFLAGS) -std=c11 src/main.c $(CORE) -o $@
tests/unit: tests/unit.c $(CORE) $(HEADERS)
	$(CC) $(CPPFLAGS) $(CFLAGS) -std=c11 tests/unit.c $(CORE) -o $@
.PHONY: test clean
test: nerve tests/unit
	./tests/unit
	sh tests/cli.sh
	sh tests/attributes.sh
	sh tests/dialog.sh
clean:
	$(RM) nerve tests/unit

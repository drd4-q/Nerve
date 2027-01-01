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

.PHONY: test-encoder
test-encoder: nerve knowledge.sqlite3
	"$(HOME)/ds/.venv/bin/python" -B tests/encoder_dialog.py
	"$(HOME)/ds/.venv/bin/python" -B tests/guard.py
	"$(HOME)/ds/.venv/bin/python" -B tests/places.py
	"$(HOME)/ds/.venv/bin/python" -B tests/morphology.py
	"$(HOME)/ds/.venv/bin/python" -B tests/conditions.py
	"$(HOME)/ds/.venv/bin/python" -B tests/time_dialog.py
	"$(HOME)/ds/.venv/bin/python" -B tests/open_questions.py
	"$(HOME)/ds/.venv/bin/python" -B tests/rejected_turn.py
	"$(HOME)/ds/.venv/bin/python" -B tests/item_forms.py
	"$(HOME)/ds/.venv/bin/python" -B tests/terminal_dialog.py
	"$(HOME)/ds/.venv/bin/python" -B tests/what_questions.py
	"$(HOME)/ds/.venv/bin/python" -B tests/events.py
	"$(HOME)/ds/.venv/bin/python" -B tests/participants.py
	"$(HOME)/ds/.venv/bin/python" -B tests/answers.py
	"$(HOME)/ds/.venv/bin/python" -B tests/readings.py
	"$(HOME)/ds/.venv/bin/python" -B tests/modifiers.py
	"$(HOME)/ds/.venv/bin/python" -B tests/clauses.py
	"$(HOME)/ds/.venv/bin/python" -B tests/rules_first.py
	"$(HOME)/ds/.venv/bin/python" -B tests/projections.py
	"$(HOME)/ds/.venv/bin/python" -B tests/documents.py
	"$(HOME)/ds/.venv/bin/python" -B tests/nominals.py
	"$(HOME)/ds/.venv/bin/python" -B tests/role_time_class.py
	"$(HOME)/ds/.venv/bin/python" -B tests/assembly.py
	"$(HOME)/ds/.venv/bin/python" -B tests/qualified_answers.py
	"$(HOME)/ds/.venv/bin/python" -B tests/occupation_count.py
	"$(HOME)/ds/.venv/bin/python" -B tests/items_order.py

.PHONY: test-knowledge
knowledge.sqlite3: build_knowledge.py data/wikidata.jsonl
	"$(HOME)/ds/.venv/bin/python" -B build_knowledge.py

test-knowledge: nerve knowledge.sqlite3
	"$(HOME)/ds/.venv/bin/python" -B tests/knowledge.py

.PHONY: test-unified
test-unified: nerve knowledge.sqlite3
	OMP_NUM_THREADS=1 "$(HOME)/ds/.venv/bin/python" -B tests/intent.py
	OMP_NUM_THREADS=1 "$(HOME)/ds/.venv/bin/python" -B tests/unified.py

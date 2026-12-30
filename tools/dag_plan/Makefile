CC ?= clang
CFLAGS ?= -std=c99 -Wall -Wextra -O2 -I/opt/homebrew/include -I/usr/local/include
LDFLAGS ?= -L/opt/homebrew/lib -L/usr/local/lib -lwren
.PHONY: plan-kit test-plan-kit
plan-kit:
	@test -f PLAN_MANIFEST.json || (echo "Build the extracted source capsule, not the repository root" >&2; exit 1)
	@mkdir -p bin
	$(CC) $(CFLAGS) -o bin/keelson tools/dag_plan/host.c $(LDFLAGS)
test-plan-kit: plan-kit
	python3 -B -m unittest discover -s test -p 'test_dag_plan*.py'

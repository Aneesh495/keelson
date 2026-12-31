/* Minimal host for deterministic offline DAG planning. No file-write, network,
 * foreign method bindings, script execution modes, or action callbacks. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <wren.h>

#define MAX_TEXT (1024u * 1024u)

static char *read_text(const char *path, size_t *length) {
    FILE *file = fopen(path, "rb");
    if (!file) return NULL;
    char *bytes = malloc(MAX_TEXT + 1u);
    if (!bytes) { fclose(file); return NULL; }
    size_t count = fread(bytes, 1, MAX_TEXT + 1u, file);
    int failed = ferror(file);
    fclose(file);
    if (failed || count == 0 || count > MAX_TEXT || memchr(bytes, 0, count)) {
        free(bytes);
        return NULL;
    }
    bytes[count] = 0;
    *length = count;
    return bytes;
}

static void release_source(WrenVM *vm, const char *name, WrenLoadModuleResult result) {
    (void)vm; (void)name;
    free((void *)result.source);
}

static WrenLoadModuleResult load_module(WrenVM *vm, const char *name) {
    (void)vm;
    WrenLoadModuleResult result = {0};
    const char *path = NULL;
    /* Only these five tracked pure modules are available in the capsule. */
    if (!strcmp(name, "core/dag_plan_input"))
        path = "src/wren/core/dag_plan_input.wren";
    else if (!strcmp(name, "./dag") || !strcmp(name, "core/dag") || !strcmp(name, "dag"))
        path = "src/wren/core/dag.wren";
    else if (!strcmp(name, "./json") || !strcmp(name, "core/json") || !strcmp(name, "json"))
        path = "src/wren/core/json.wren";
    else if (!strcmp(name, "./priority_queue") || !strcmp(name, "core/priority_queue") || !strcmp(name, "priority_queue"))
        path = "src/wren/core/priority_queue.wren";
    else if (!strcmp(name, "./errors") || !strcmp(name, "core/errors") || !strcmp(name, "errors"))
        path = "src/wren/core/errors.wren";
    if (path) {
        size_t length = 0;
        result.source = read_text(path, &length);
        if (result.source) result.onComplete = release_source;
    }
    return result;
}

static void error_fn(WrenVM *vm, WrenErrorType type, const char *module,
                     int line, const char *message) {
    (void)vm; (void)type;
    fprintf(stderr, "%s:%d: %s\n", module ? module : "plan", line, message);
}

static void diagnostic_write(WrenVM *vm, const char *text) {
    (void)vm;
    fputs(text, stderr);
}

int main(int argc, char **argv) {
    if (argc != 3 || strcmp(argv[1], "plan")) {
        fprintf(stderr, "Usage: bin/keelson plan <input.json>\n");
        return 1;
    }
    size_t length = 0;
    char *bytes = read_text(argv[2], &length);
    if (!bytes) {
        fprintf(stderr, "Expected nonempty JSON text within one MiB\n");
        return 1;
    }
    WrenConfiguration configuration;
    wrenInitConfiguration(&configuration);
    configuration.loadModuleFn = load_module;
    configuration.errorFn = error_fn;
    configuration.writeFn = diagnostic_write;
    WrenVM *vm = wrenNewVM(&configuration);
    if (!vm) { free(bytes); return 2; }
    int rc = 1;
    const char *module = "keelson_plan";
    if (wrenInterpret(vm, module, "import \"core/dag_plan_input\" for DagPlanInput") == WREN_RESULT_SUCCESS) {
        wrenEnsureSlots(vm, 2);
        wrenGetVariable(vm, module, "DagPlanInput", 0);
        wrenSetSlotBytes(vm, 1, bytes, length);
        WrenHandle *call = wrenMakeCallHandle(vm, "analyzeJson(_)");
        WrenInterpretResult status = wrenCall(vm, call);
        wrenReleaseHandle(vm, call);
        if (status == WREN_RESULT_SUCCESS && wrenGetSlotType(vm, 0) == WREN_TYPE_STRING) {
            printf("%s\n", wrenGetSlotString(vm, 0));
            rc = 0;
        }
    }
    wrenFreeVM(vm);
    free(bytes);
    return rc;
}

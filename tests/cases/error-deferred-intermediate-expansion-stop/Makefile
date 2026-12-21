.DEFAULT_GOAL := all
.SECONDARY: before broken after
all: before broken after ; @$(file >>events,all):
before: ; @$(file >>events,before):
broken: ; @$(error fatal deferred expansion):
after: ; @$(file >>events,after):

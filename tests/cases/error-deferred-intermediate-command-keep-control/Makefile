.DEFAULT_GOAL := all
.SECONDARY: before broken after
all: before broken after ; @$(file >>events,all):
before: ; @$(file >>events,before):
broken: ; @false
after: ; @$(file >>events,after):

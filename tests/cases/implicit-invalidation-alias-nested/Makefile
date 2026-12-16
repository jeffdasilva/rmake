.SECONDEXPANSION:
%.none: $$(info looking=[$$@]) %.missing ; @:
%.run: %.none ; @:
%.one: inputs/./copy.run ; @echo selected=[$<]
%.two: inputs/../inputs/copy.run ; @echo selected=[$<]
a.one b.two:
after: a.one ; @:
all: after b.two ; @:

.SUFFIXES:
.SUFFIXES: .src .obj
.src.obj: ; @echo converted-$@
%.obj: %.src ; @echo obsolete
%.obj: | %.src ; @echo selected-$@-$^-$|
item.src: ; @:

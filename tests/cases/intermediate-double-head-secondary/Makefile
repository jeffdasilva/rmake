.SECONDARY: item.mid
%.out: %.mid ; @$(info parent=[$<])cat $<
item.mid:: seed ; @printf 'new\n' > $@
seed: ; @:

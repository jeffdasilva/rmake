$(file >item.mid,original)
%.out: %.mid ; @$(info parent=[$<])cat $<
item.mid:: seed ; @printf 'new\n' > $@
seed: ; @:

MAKEFLAGS += --include-dir=pool
$(info search=[$(filter bootstrap pool,$(.INCLUDE_DIRS))])
include part.mk
HOME := ./pool
include ~/part.mk ~/fresh.mk

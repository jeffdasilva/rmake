dest: private export TOKEN ?= $(file >>default.txt,first-[$@]-[$(origin TOKEN)])first
dest: private TOKEN ?= $(file >>default.txt,second-[$@]-[$(origin TOKEN)])second
dest: unexport TOKEN ?= $(file >>default.txt,third-[$@]-[$(origin TOKEN)])third

set -eu

wait_for() {
    attempts=0
    while test ! -f "$1" && test "$attempts" -lt 150; do
        sleep .02
        attempts=$((attempts + 1))
    done
    test -f "$1"
}

case "$1" in
    first)
        : > first-started
        if wait_for second-started; then
            echo overlap >> seen
        else
            echo serialized >> seen
        fi
        echo first >> seen
        : > first-finished
        touch -d @1600000000 first.mk
        ;;
    second)
        wait_for first-started
        : > second-started
        wait_for first-finished
        echo second >> seen
        touch -d @1600000000 second.mk
        ;;
esac

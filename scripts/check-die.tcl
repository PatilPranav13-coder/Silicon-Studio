# Optional supplemental Magic full DRC. Run from the exported job directory
# with CHIP_TOP set and the SKY130A magicrc loaded. Keep the complete log.
drc off
gds readonly true
gds rescale false
gds read final.gds
load $::env(CHIP_TOP)
select top cell
expand
drc style drc(full)
drc on
drc catchup
drc check
drc catchup
select top cell
set count 0
foreach {rule boxes} [drc listall why] {
    puts "$rule [llength $boxes] [lrange $boxes 0 1]"
    incr count [llength $boxes]
}
puts "DRC COUNT $count"
quit -noprompt

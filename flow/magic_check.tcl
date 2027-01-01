drc off
gds readonly true
gds rescale false
if {[info exists ::env(CORE_ONLY)]} {gds read core.gds} else {gds read final.gds}
load $::env(CHIP_TOP)
select top cell
# This is connectivity extraction. Timing separately uses OpenRCX SPEF.
extract no capacitance
extract no coupling
extract no resistance
extract no adjust
extract all
ext2spice lvs
ext2spice -o extracted.spice
expand
drc style drc(full)
drc on
drc catchup
drc check
drc catchup
select top cell
set count 0
foreach {rule boxes} [drc listall why] {
    puts "$rule [llength $boxes] $boxes"
    incr count [llength $boxes]
}
puts "DRC COUNT $count"
quit -noprompt

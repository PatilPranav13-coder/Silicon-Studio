source setup.tcl
read_lef -tech -library tech.lef
read_lef -library cells.lef
read_liberty $::env(CORNER)
read_def final.def
read_sdc chip.sdc
set_propagated_clock [all_clocks]
if {[info exists ::env(SPEF)]} {read_spef $::env(SPEF)} else {read_spef chip.spef}
check_setup -verbose
report_parasitic_annotation -report_unannotated
report_check_types -violators -max_slew -max_capacitance -max_fanout -digits 4
report_checks -path_delay max -digits 4
report_checks -path_delay min -digits 4
report_worst_slack -max -digits 4
report_worst_slack -min -digits 4
report_tns -max
report_tns -min
puts "TIMING COMPLETE"

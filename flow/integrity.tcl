source setup.tcl
read_lef -tech -library tech.lef
read_lef -library cells.lef
read_liberty $::env(CORNER)
read_def final.def
read_sdc chip.sdc
set_propagated_clock [all_clocks]
read_spef $::env(SPEF)
source power_rc.tcl
set_power_activity -input -activity $::env(ACTIVITY) -duty 0.5
report_power -digits 7
set_pdnsim_net_voltage -net VDD -voltage $::env(VOLTS)
set_pdnsim_net_voltage -net VSS -voltage 0
foreach net {VDD VSS} {
    analyze_power_grid -net $net -vsrc $net.loc -voltage_file $net.csv -enable_em -em_outfile $net.em
}
puts "POWER COMPLETE"

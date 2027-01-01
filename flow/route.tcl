source setup.tcl
set_thread_count 2
read_lef -tech -library tech.lef
read_lef -library cells.lef
if {$signoff} {
    set hd /opt/sky/sky130A/libs.ref/sky130_fd_sc_hd
    read_liberty $hd/lib/sky130_fd_sc_hd__ss_100C_1v60.lib
} else {
    read_liberty cells.lib
}
read_verilog mapped.v
link_design $top
read_sdc constraints.sdc
source setRC.tcl
puts "STAGE Floorplan"
initialize_floorplan -die_area [list 0 0 $width $height] -core_area [list $margin $margin [expr {$width-$margin}] [expr {$height-$margin}]] -site $site
source make_tracks.tcl
source global_connect.tcl
global_connect
source tapcell.tcl
global_connect
source pdn.tcl
pdngen
source fastroute.tcl
if {$signoff} {
    source pins.tcl
    set_dont_use sky130_fd_sc_hd__buf_16
    buffer_ports -outputs -buffer_cell sky130_fd_sc_hd__buf_12
} else {
    place_pins -hor_layers $horizontal -ver_layers $vertical
}
write_def floorplan.def
puts "STAGE Placement"
global_placement -density $density
estimate_parasitics -placement
if {$signoff} {repair_design -slew_margin 12 -cap_margin 12} else {repair_design}
detailed_placement
check_placement -verbose
write_def placement.def
puts "STAGE Clock tree"
if {$clocked} {
    clock_tree_synthesis -buf_list $buffer -root_buf $buffer -sink_clustering_enable
    detailed_placement
    set_propagated_clock [all_clocks]
    estimate_parasitics -placement
    repair_timing -setup
    repair_timing -hold
    detailed_placement
    report_cts
}
global_connect
check_placement
write_def clock.def
puts "STAGE Global routing"
pin_access
global_route -guide_file route.guide -verbose
estimate_parasitics -global_routing
write_verilog routed.v
if {$signoff} {write_cdl -masters [list $hd/cdl/sky130_fd_sc_hd.cdl] schematic.cdl}
filler_placement $fillers
global_connect
check_placement
puts "STAGE Detailed routing"
detailed_route -output_drc routing.drc -output_guide_coverage coverage.csv -verbose 1
if {![design_is_routed]} {error "Incomplete routing"}
write_def final.def
report_wire_length -summary -detailed_route
check_antennas -report_file antenna.rpt
check_power_grid -net VDD
check_power_grid -net VSS
puts "STAGE Extraction"
define_process_corner -ext_model_index 0 X
extract_parasitics -ext_model_file rcx_patterns.rules
write_spef final.spef
read_spef final.spef
report_design_area
if {$clocked} {
    report_checks -path_delay max -digits 4
    report_checks -path_delay min -digits 4
    report_worst_slack -max -digits 4
    report_worst_slack -min -digits 4
}
report_power
puts "ROUTE COMPLETE"

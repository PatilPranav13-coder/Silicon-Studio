source setup.tcl
read_lef -tech -library tech.lef
read_lef -library cells.lef
read_liberty cells.lib
read_def final.def
define_process_corner -ext_model_index 0 X
extract_parasitics -ext_model_file $::env(RULES)
write_spef $::env(SPEF)
puts "EXTRACTION COMPLETE"

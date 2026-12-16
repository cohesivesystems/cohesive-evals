-- One committed reservation stream, with additional source facts for the index subscriber.
CREATE PUBLICATION line_changes FOR TABLE :"lines";
CREATE PUBLICATION index_inputs FOR TABLE :"orders", pick_stock;

package com.example;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import org.junit.jupiter.api.Test;

class InventoryTest {
    @Test
    void reserveReducesStock() {
        Inventory inventory = new Inventory();
        inventory.add("apple", 5);
        assertTrue(inventory.reserve("apple", 3));
        assertEquals(2, inventory.available("apple"));
    }

    @Test
    void reserveFailsWhenShort() {
        Inventory inventory = new Inventory();
        inventory.add("apple", 1);
        assertFalse(inventory.reserve("apple", 2));
    }
}

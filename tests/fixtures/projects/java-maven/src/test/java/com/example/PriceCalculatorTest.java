package com.example;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;

import org.junit.jupiter.api.Test;

class PriceCalculatorTest {
    private final PriceCalculator calculator = new PriceCalculator();

    @Test
    void applyDiscountTakesPercentageOff() {
        assertEquals(90.0, calculator.applyDiscount(100, 10), 1e-9);
    }

    @Test
    void applyDiscountRejectsBadPercent() {
        assertThrows(IllegalArgumentException.class, () -> calculator.applyDiscount(100, 120));
    }

    @Test
    void addTax() {
        assertEquals(110.0, calculator.addTax(100, 0.1), 1e-9);
    }
}

package com.example;

public class PriceCalculator {

    public double applyDiscount(double amount, double percent) {
        if (percent < 0 || percent > 100) {
            throw new IllegalArgumentException("percent must be between 0 and 100");
        }
        return amount * (1 - percent / 100);
    }

    public double addTax(double amount, double rate) {
        return amount * (1 + rate);
    }
}

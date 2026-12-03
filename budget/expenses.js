"use strict";

// Checklist items are prompts. Only saved amounts become budget entries.
const expenseCatalog = {
  Utilities: {
    hint: "Use your share of each bill. If water, sewer and trash come on one bill, enter the combined amount once. Skip services covered by rent.",
    bills: ["Electricity (power)", "Natural gas (heating or cooking)", "Water", "Sewer / wastewater (sewage)", "Garbage / trash pickup", "Recycling pickup", "Combined utility bill", "Stormwater / drainage fee", "Propane / LP tank refill", "Heating oil or firewood", "Well / septic service", "Home internet / broadband", "Mobile phone plan", "Landline", "Cable or satellite TV"]
  },
  Home: {
    hint: "Enter your share of rent or the mortgage. Check whether your mortgage payment already covers property taxes and insurance through escrow.",
    bills: ["Rent / room rent", "Mortgage payment", "Lot rent / manufactured home", "Property tax paid separately", "Homeowners insurance", "Renters insurance", "Flood insurance", "Condo / HOA fees", "Home repairs", "Furnace / AC servicing", "Appliance repair or replacement", "Snow removal / road salt", "Lawn care", "Pest control", "Household cleaning supplies", "Laundry / laundromat", "Furniture & housewares", "Security monitoring", "Storage unit", "Moving costs / security deposit"]
  },
  Food: {
    hint: "Count the part you pay out of pocket. Give takeout and work lunches their own lines if you want to track them.",
    bills: ["Groceries", "Dining out", "Takeout / food delivery", "Coffee / snacks away from home", "Work lunches", "Meal kit"]
  },
  Transport: {
    hint: "For more than one vehicle, add a separate line and put the vehicle name on it. Annual registration and winter tires can be budgeted across the year.",
    bills: ["Car loan payment", "Vehicle lease", "Auto insurance", "Gasoline / diesel", "Public EV charging", "Oil changes / routine maintenance", "Vehicle repairs", "Tires / winter tires", "Vehicle registration / plate tabs", "Parking", "Tolls", "Bus / transit pass", "Rideshare / taxi", "Bicycle maintenance", "Roadside assistance"]
  },
  Health: {
    hint: "Include what you pay after insurance. Use take-home pay for income and skip premiums already deducted from that pay.",
    bills: ["Health insurance premium", "Dental insurance", "Vision insurance", "Doctor / clinic copays", "Hospital / deductible payments", "Prescriptions", "Over-the-counter medicines", "Dental care", "Glasses / contacts", "Mental health care", "Medical equipment / supplies", "Physical therapy"]
  },
  "Children & care": {
    hint: "Think through school days, school breaks and anyone who depends on you for care.",
    bills: ["Childcare / daycare / preschool", "Babysitting", "Before / after-school care", "Summer camp", "Diapers / wipes", "Baby formula", "School meals", "Children’s clothing", "Sports / activity fees", "Child support paid", "Family support / remittances", "Elder care", "Disability support / respite care"]
  },
  Education: {
    hint: "Use the frequency on the bill, including term or annual charges. Loan repayments have their own lines under Debt.",
    bills: ["Tuition", "School fees / field trips", "Books / school supplies", "Tutoring", "School technology", "Training / exam fees"]
  },
  Pets: {
    hint: "Include routine care and any amount set aside for unexpected veterinary visits.",
    bills: ["Pet food", "Litter / supplies", "Veterinary visits / vaccines", "Pet medication", "Pet insurance", "Grooming", "Boarding / pet sitting", "Pet license", "Pet rent"]
  },
  Lifestyle: {
    hint: "Check your statements for monthly subscriptions and annual renewals.",
    bills: ["Clothing / shoes", "Haircuts / grooming", "Toiletries", "Streaming subscriptions", "Apps / cloud storage", "Gym / fitness", "Hobbies / games", "Books / entertainment", "Events / tickets", "Alcohol", "Tobacco"]
  },
  Debt: {
    hint: "Include payments toward an existing balance. If you already counted new card purchases under food or other bills, counting their repayment too would double your spending.",
    bills: ["Credit card debt repayment", "Student loan payment", "Personal loan payment", "Medical debt repayment", "Buy now, pay later installment", "Debt collection payment", "Back taxes / payment plan", "Money owed to family"]
  },
  "Work & taxes": {
    hint: "For contract or gig work, include costs you pay yourself. Enter an expense here only if you have not already subtracted it from your income.",
    bills: ["Work tools / equipment", "Uniforms / work shoes", "Professional licenses", "Union / professional dues", "Business insurance", "Business software", "Estimated tax payments", "Tax preparation"]
  },
  Savings: {
    hint: "These transfers reduce what is available to spend. Count a future purchase once if money has already been set aside for it.",
    bills: ["Emergency fund", "Home repair savings", "Replacement vehicle savings", "College savings", "Retirement from take-home pay", "Holiday / gift savings", "Vacation savings", "Down payment savings"]
  },
  Other: {
    hint: "Use This month only for a single expense. Use a custom entry for anything missing.",
    bills: ["Life insurance", "Disability insurance", "Bank / ATM fees", "Gifts", "Donations", "Travel / lodging", "Legal / court fees", "Spousal support paid", "Funeral / family emergency", "Other household expense"]
  }
};
// Older releases stored these estimates as single editable entries.
const bundledEstimates = {
  "Housing & household costs": "Home", "Utilities & fuels": "Utilities",
  Transportation: "Transport", Healthcare: "Health",
  "Entertainment & reading": "Lifestyle", "Clothing & personal care": "Lifestyle",
  Education: "Education", "Gifts & contributions": "Other",
  "Alcohol & tobacco": "Lifestyle", Miscellaneous: "Other"
};

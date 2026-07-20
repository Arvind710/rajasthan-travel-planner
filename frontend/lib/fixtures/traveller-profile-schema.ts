import type { JsonSchema } from "@/lib/schema-form";

/**
 * A checked-in snapshot of shared/schemas/TravellerProfile.schema.json (the
 * exact output of `TravellerProfile.model_json_schema()`), used by
 * fixture-mode useSchemaFields() as a stand-in for a live GET /meta/schema
 * call. Live mode always fetches the real thing over the network — this
 * snapshot only has to stay roughly in sync for fixture/dev/test purposes,
 * the same relationship lib/types/traveller.ts (generated) has to the
 * backend model. Regenerate by re-running this file's generating command
 * documented in PROGRESS.md if the backend schema changes materially.
 */
export const TRAVELLER_PROFILE_SCHEMA: JsonSchema = {
  "$defs": {
    "AccommodationPrefs": {
      "properties": {
        "property_character": {
          "$ref": "#/$defs/Slot_list_StayCharacter__",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "star_band": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "must_have_amenities": {
          "$ref": "#/$defs/Slot_list_str__",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "location_pref": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "one_splurge_night": {
          "$ref": "#/$defs/Slot_bool_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "desert_camp_pref": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        }
      },
      "title": "AccommodationPrefs",
      "type": "object"
    },
    "BudgetProfile": {
      "properties": {
        "total_budget": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "budget_style": {
          "$ref": "#/$defs/Slot_BudgetStyle_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "splurge_priorities": {
          "$ref": "#/$defs/Slot_list_str__",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "comfort_bands": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "payment_prefs": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        }
      },
      "title": "BudgetProfile",
      "type": "object"
    },
    "BudgetStyle": {
      "enum": [
        "backpacker",
        "mid_range",
        "premium",
        "luxury",
        "mixed"
      ],
      "title": "BudgetStyle",
      "type": "string"
    },
    "ContextualInputs": {
      "properties": {
        "season_weather": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "festival_calendar": {
          "$ref": "#/$defs/Slot_list_str__",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "monument_data": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "wildlife_windows": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "local_realities": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        }
      },
      "title": "ContextualInputs",
      "type": "object"
    },
    "DietaryProfile": {
      "enum": [
        "veg",
        "non_veg",
        "jain",
        "vegan",
        "halal",
        "gluten_free"
      ],
      "title": "DietaryProfile",
      "type": "string"
    },
    "IntercityMode": {
      "enum": [
        "private_car",
        "self_drive",
        "train",
        "bus",
        "flight",
        "palace_on_wheels"
      ],
      "title": "IntercityMode",
      "type": "string"
    },
    "Interest": {
      "enum": [
        "forts_palaces",
        "desert_dunes",
        "wildlife",
        "food",
        "crafts_textiles",
        "spirituality_temples",
        "architecture_stepwells",
        "photography",
        "nightlife",
        "wellness",
        "rural_life"
      ],
      "title": "Interest",
      "type": "string"
    },
    "PaceLevel": {
      "enum": [
        "relaxed",
        "balanced",
        "packed"
      ],
      "title": "PaceLevel",
      "type": "string"
    },
    "PartyProfile": {
      "properties": {
        "group_composition": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "mobility": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "health": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "dietary": {
          "$ref": "#/$defs/Slot_list_DietaryProfile__",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "street_food_adventurousness": {
          "$ref": "#/$defs/Slot_int_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "languages": {
          "$ref": "#/$defs/Slot_list_str__",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "nationality": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "solo_female_mode": {
          "$ref": "#/$defs/Slot_bool_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "special_occasion": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "prior_experience": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        }
      },
      "title": "PartyProfile",
      "type": "object"
    },
    "Provenance": {
      "enum": [
        "explicit",
        "inferred",
        "unknown"
      ],
      "title": "Provenance",
      "type": "string"
    },
    "Slot_BudgetStyle_": {
      "properties": {
        "value": {
          "anyOf": [
            {
              "$ref": "#/$defs/BudgetStyle"
            },
            {
              "type": "null"
            }
          ],
          "default": null
        },
        "status": {
          "$ref": "#/$defs/Provenance",
          "default": "unknown"
        },
        "confidence": {
          "anyOf": [
            {
              "type": "number"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Confidence"
        }
      },
      "title": "Slot[BudgetStyle]",
      "type": "object"
    },
    "Slot_PaceLevel_": {
      "properties": {
        "value": {
          "anyOf": [
            {
              "$ref": "#/$defs/PaceLevel"
            },
            {
              "type": "null"
            }
          ],
          "default": null
        },
        "status": {
          "$ref": "#/$defs/Provenance",
          "default": "unknown"
        },
        "confidence": {
          "anyOf": [
            {
              "type": "number"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Confidence"
        }
      },
      "title": "Slot[PaceLevel]",
      "type": "object"
    },
    "Slot_bool_": {
      "properties": {
        "value": {
          "anyOf": [
            {
              "type": "boolean"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Value"
        },
        "status": {
          "$ref": "#/$defs/Provenance",
          "default": "unknown"
        },
        "confidence": {
          "anyOf": [
            {
              "type": "number"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Confidence"
        }
      },
      "title": "Slot[bool]",
      "type": "object"
    },
    "Slot_dict_Interest__int__": {
      "properties": {
        "value": {
          "anyOf": [
            {
              "additionalProperties": {
                "type": "integer"
              },
              "propertyNames": {
                "$ref": "#/$defs/Interest"
              },
              "type": "object"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Value"
        },
        "status": {
          "$ref": "#/$defs/Provenance",
          "default": "unknown"
        },
        "confidence": {
          "anyOf": [
            {
              "type": "number"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Confidence"
        }
      },
      "title": "Slot[dict[Interest, int]]",
      "type": "object"
    },
    "Slot_int_": {
      "properties": {
        "value": {
          "anyOf": [
            {
              "type": "integer"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Value"
        },
        "status": {
          "$ref": "#/$defs/Provenance",
          "default": "unknown"
        },
        "confidence": {
          "anyOf": [
            {
              "type": "number"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Confidence"
        }
      },
      "title": "Slot[int]",
      "type": "object"
    },
    "Slot_list_DietaryProfile__": {
      "properties": {
        "value": {
          "anyOf": [
            {
              "items": {
                "$ref": "#/$defs/DietaryProfile"
              },
              "type": "array"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Value"
        },
        "status": {
          "$ref": "#/$defs/Provenance",
          "default": "unknown"
        },
        "confidence": {
          "anyOf": [
            {
              "type": "number"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Confidence"
        }
      },
      "title": "Slot[list[DietaryProfile]]",
      "type": "object"
    },
    "Slot_list_IntercityMode__": {
      "properties": {
        "value": {
          "anyOf": [
            {
              "items": {
                "$ref": "#/$defs/IntercityMode"
              },
              "type": "array"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Value"
        },
        "status": {
          "$ref": "#/$defs/Provenance",
          "default": "unknown"
        },
        "confidence": {
          "anyOf": [
            {
              "type": "number"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Confidence"
        }
      },
      "title": "Slot[list[IntercityMode]]",
      "type": "object"
    },
    "Slot_list_StayCharacter__": {
      "properties": {
        "value": {
          "anyOf": [
            {
              "items": {
                "$ref": "#/$defs/StayCharacter"
              },
              "type": "array"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Value"
        },
        "status": {
          "$ref": "#/$defs/Provenance",
          "default": "unknown"
        },
        "confidence": {
          "anyOf": [
            {
              "type": "number"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Confidence"
        }
      },
      "title": "Slot[list[StayCharacter]]",
      "type": "object"
    },
    "Slot_list_str__": {
      "properties": {
        "value": {
          "anyOf": [
            {
              "items": {
                "type": "string"
              },
              "type": "array"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Value"
        },
        "status": {
          "$ref": "#/$defs/Provenance",
          "default": "unknown"
        },
        "confidence": {
          "anyOf": [
            {
              "type": "number"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Confidence"
        }
      },
      "title": "Slot[list[str]]",
      "type": "object"
    },
    "Slot_str_": {
      "properties": {
        "value": {
          "anyOf": [
            {
              "type": "string"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Value"
        },
        "status": {
          "$ref": "#/$defs/Provenance",
          "default": "unknown"
        },
        "confidence": {
          "anyOf": [
            {
              "type": "number"
            },
            {
              "type": "null"
            }
          ],
          "default": null,
          "title": "Confidence"
        }
      },
      "title": "Slot[str]",
      "type": "object"
    },
    "StayCharacter": {
      "enum": [
        "haveli",
        "palace",
        "boutique",
        "chain",
        "hostel",
        "homestay",
        "desert_camp",
        "eco_lodge"
      ],
      "title": "StayCharacter",
      "type": "string"
    },
    "TasteProfile": {
      "properties": {
        "interest_weights": {
          "$ref": "#/$defs/Slot_dict_Interest__int__",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "iconic_offbeat_dial": {
          "$ref": "#/$defs/Slot_int_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "pace": {
          "$ref": "#/$defs/Slot_PaceLevel_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "crowd_tolerance": {
          "$ref": "#/$defs/Slot_int_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "luxury_authenticity_dial": {
          "$ref": "#/$defs/Slot_int_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "guided_independent": {
          "$ref": "#/$defs/Slot_int_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "morning_night": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "shopping_interests": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "photography_intent": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "ethical_prefs": {
          "$ref": "#/$defs/Slot_list_str__",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "nightlife_style": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "wellness": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        }
      },
      "title": "TasteProfile",
      "type": "object"
    },
    "TransportPrefs": {
      "properties": {
        "intercity_mode": {
          "$ref": "#/$defs/Slot_list_IntercityMode__",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "max_drive_hours_per_day": {
          "$ref": "#/$defs/Slot_int_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "road_trip_appetite": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "intracity_pref": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "arrival_departure_buffers": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        }
      },
      "title": "TransportPrefs",
      "type": "object"
    },
    "TripFundamentals": {
      "properties": {
        "travel_dates": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "date_flexibility": {
          "$ref": "#/$defs/Slot_int_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "trip_duration": {
          "$ref": "#/$defs/Slot_int_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "origin": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "entry_exit_prefs": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        },
        "onward_travel": {
          "$ref": "#/$defs/Slot_str_",
          "default": {
            "value": null,
            "status": "unknown",
            "confidence": null
          }
        }
      },
      "title": "TripFundamentals",
      "type": "object"
    }
  },
  "properties": {
    "fundamentals": {
      "$ref": "#/$defs/TripFundamentals",
      "default": {
        "travel_dates": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "date_flexibility": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "trip_duration": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "origin": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "entry_exit_prefs": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "onward_travel": {
          "confidence": null,
          "status": "unknown",
          "value": null
        }
      }
    },
    "party": {
      "$ref": "#/$defs/PartyProfile",
      "default": {
        "group_composition": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "mobility": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "health": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "dietary": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "street_food_adventurousness": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "languages": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "nationality": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "solo_female_mode": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "special_occasion": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "prior_experience": {
          "confidence": null,
          "status": "unknown",
          "value": null
        }
      }
    },
    "budget": {
      "$ref": "#/$defs/BudgetProfile",
      "default": {
        "total_budget": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "budget_style": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "splurge_priorities": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "comfort_bands": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "payment_prefs": {
          "confidence": null,
          "status": "unknown",
          "value": null
        }
      }
    },
    "taste": {
      "$ref": "#/$defs/TasteProfile",
      "default": {
        "interest_weights": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "iconic_offbeat_dial": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "pace": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "crowd_tolerance": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "luxury_authenticity_dial": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "guided_independent": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "morning_night": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "shopping_interests": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "photography_intent": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "ethical_prefs": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "nightlife_style": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "wellness": {
          "confidence": null,
          "status": "unknown",
          "value": null
        }
      }
    },
    "accommodation": {
      "$ref": "#/$defs/AccommodationPrefs",
      "default": {
        "property_character": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "star_band": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "must_have_amenities": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "location_pref": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "one_splurge_night": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "desert_camp_pref": {
          "confidence": null,
          "status": "unknown",
          "value": null
        }
      }
    },
    "transport": {
      "$ref": "#/$defs/TransportPrefs",
      "default": {
        "intercity_mode": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "max_drive_hours_per_day": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "road_trip_appetite": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "intracity_pref": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "arrival_departure_buffers": {
          "confidence": null,
          "status": "unknown",
          "value": null
        }
      }
    },
    "contextual": {
      "$ref": "#/$defs/ContextualInputs",
      "default": {
        "season_weather": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "festival_calendar": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "monument_data": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "wildlife_windows": {
          "confidence": null,
          "status": "unknown",
          "value": null
        },
        "local_realities": {
          "confidence": null,
          "status": "unknown",
          "value": null
        }
      }
    },
    "schema_version": {
      "const": "1",
      "default": "1",
      "title": "Schema Version",
      "type": "string"
    }
  },
  "title": "TravellerProfile",
  "type": "object"
} as unknown as JsonSchema;

# Swiggy MCP: live response shapes (read-only calls, 16 Dec 2026)

The team approved these calls. They were made from the team's `/mcp` session, and **no cart, booking or order tool was called**. Location was DJSCE, about 19.1072, 72.8370 (approximate). No personal data came back: the account has no saved addresses and no active orders. Restaurant and event names are public catalogue data, and the fixtures should use fictional names.

The account has no saved address, so these tools **could not be sampled**, because each needs an `addressId`: `get_food_cart`, `fetch_food_coupons`, `get_food_orders`, `get_restaurant_menu`, `place_food_order`, `check_payment_status`. Their shapes stay "tolerant parse" until the live COD run (lane F). For that run the host must first **save the campus address in the Swiggy app**, because we never call `create_address`.

## Findings that change code

1. **Food money is rupees, as JSON numbers.** Examples: `search_menu` `items[].price: 299`, variation `price: 25`, addon `price: 15`. Convert at the boundary with `paise = round(Decimal(str(v)) * 100)`. Never use float maths.
2. **Variation prices are additive (`priceModel: "additive"`).** Each variation group has one entry with `default: 1`. Variations with no `price` add ₹0. `inStock` is the number `1`, or the key is **absent** (absent means not confirmed in stock, so treat it as unavailable). `hasVariants` and `hasAddons` are booleans. Most thalis have variants, so M1's rule "items that need customisation are disabled" would hide most of the menu. Instead, **allow items whose every variation group has a `default: 1` in-stock choice, and send those defaults.** Disable an item only when there is no such default or it needs addons (`minAddons > 0`).
3. **The legacy `variations[]` format** uses `{name, id, groupId, price?, isVeg, default?, inStock?}`. To add to cart, send `variants: [{group_id: groupId, variation_id: id}]`. `variantsV2` was not seen in these samples.
4. **Addons** look like `{groupId, groupName, choices[{id, name, price}], maxAddons, maxFreeAddons}`. To add to cart, send `addons: [{group_id, choice_id}]` in snake_case.
5. **`get_addresses` has no top-level `defaultAddressId` when there are no addresses.** Shape: `{addresses: [], total, pagination{page,pageSize,total,totalPages,hasMore}, resolution{resolutionSource: "no_saved_address", needsUserClarification, candidateAddressIds: []}}`. The UI needs an empty state: "Save your campus address in the Swiggy app, then come back."
6. **`get_payment_options` with no cart** returns `{allMethods: [], agenticPaymentEligible: false, paymentAmount: null, placeOrderToolName: "place_food_order"}`. `agenticPaymentEligible: false` means **UPI is not available to this account**, so COD is the path for the live run. With an empty `allMethods`, show only COD, and only if `cod` is present once a cart exists. Otherwise show "No payment method available".
7. **Dineout `get_available_slots` returns its slot list outside the text content.** The text JSON holds only `{restaurantId, date, message: "Found 420 available slot(s)…", latitude, longitude}`, and the slots are in MCP **`structuredContent`**. Our client must read `result.structuredContent` when present and fall back to the text JSON. This probably applies to other widget-backed tools too.
8. **Scenes money is a protobuf Money object:** `{currencyCode: "INR", units: "349", nanos: 0}`, with `units` as a **string**. `paise = int(units) * 100 + nanos // 10_000_000`.
9. **Food tracking with no active orders** returns `{orders: [], statusMessage}`.

## Shapes

### Food `search_restaurants` (query, lat/lng)
`{restaurants[], dishes[], total, totalRestaurants, totalDishes, query, hasMore, nextOffset}`

Each restaurant: `{id: "386695" (string), name, cuisines: [str], avgRating: 4.7 (number), totalRatings: "4.2K+" (string), costForTwo: "₹200 for two" (display string), areaName, distanceKm: 1.7, deliveryTimeMinutes: 25, deliveryTimeRange: "20-30 MINS", imageUrl, availabilityStatus: "OPEN"}`. A name may carry "(Ad)".

There is **no veg flag at restaurant level**. Use the items' `isVeg`.

### Food `search_menu` (query, lat/lng, restaurantIdOfAddedItem)
`{items[], total, query, restaurantIdOfAddedItem, hasMore, nextOffset, totalItems}`

Each item: `{name, price: 299, isVeg: bool, menu_item_id: "74108382", inStock: 1, restaurant_id, restaurant_name, imageUrl, rating: "4.9" (string), totalRatings: "13", hasVariants, hasAddons, priceModel?: "additive", isBestseller?, restaurant_area, deliveryTimeRange, deliveryTimeMinutes, distanceKm, variations?: [...], addons?: [...]}`

### Food `track_food_order` ()
`{orders: [], statusMessage: "Tracking information retrieved successfully"}`

### Dineout `search_restaurants_dineout`
`{restaurants[], message, latitude, longitude, total, offset, nextOffset}`

Each restaurant: `{id: "945107", name, cuisine: [str], locality, area, rating: {value: "4.6" (string), count}, costForTwo: "₹500 for two", imageUrl, distance: "4 km" (string), highlights[], offers[{offerTitle, offerDescription}], bankOffers[], vendorHighlights[], availableDeals[]}`

### Dineout `get_available_slots`
Text: `{restaurantId, date, message, latitude, longitude}`. The slots are in `structuredContent` (see finding 7). The slot field names come from the tool description: `dateStr`, `reservationTime`, `displayTime`, `slotGroupName`, `deals[]{slotId, itemId, title, isFree, bookingPrice}`.

### Scenes `discover_events` (lat/lng)
`{events[{eventId, eventName, venueName, area, date: "Sun, 20 Dec onwards" (display), price: "Starts at ₹249" (display)}], collectionChips: []}`

Chips can be empty.

### Scenes `list_event_shows` (eventId, lat/lng)
```
{eventShowListing:
  {dateSummary[{date{year,month,day}, totalAvailableInventory, status}],
   venueDetails[{id, name, location{latLng{latitude,longitude}}, address, distance (metres), localityDisplayName}],
   dateGroupedEventShow[
     {date,
      eventShow[{id: "100598608" (string; create_event_cart wants a number),
                 timeRange{startTime,endTime} (UTC ISO),
                 venue{venueId},
                 maxAvailableInventory,
                 tickets[{id: "1457554", name, availableInventory,
                          price{price{currencyCode,units,nanos}, discountedPrice{…}, coverCharge{…}},
                          tnc (HTML), status}],
                 purchaseRules{allowedCovers{min,max}, allowedType},
                 status, show_time_unix, show_time_ist}]}],
   eventInfo{id, name, languages[], eventDuration, seatingArrangement, tags[], …}},
 status{code, message}}
```

- `tnc` is HTML. Render it as plain text or sanitise it; never use raw `innerHTML`.
- Pass `showId` as `int(id)`.
- Pass `show_time_unix` through unchanged.
- Bookable shows have `status: "ENTITIES_DISCOVERY_STATE_ON_SALE"`.

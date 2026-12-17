# Evaluation results (duckdb backend, model gemini-3.5-flash-lite)

Run: 20261217_055056, 54 questions

| Slice | Answer accuracy | Correct tool routing |
| --- | --- | --- |
| data | 88% (28/32) | 100% (32/32) |
| doc | 71% (12/17) | 76% (13/17) |
| both | 100% (5/5) | 100% (5/5) |
| **all** | **83% (45/54)** | 93% (50/54) |

Median latency: 3.9 s per question

## Failures

- **D19** On which date in 2019 did Delhi record its highest daily average AQI?  
  gold: `2019-11-13`  
  agent: In 2019, Delhi recorded its highest daily average AQI on November 13, reaching 465.55 in the "Severe" category. According to CPCB guidelines, a Severe AQI level affects healthy people and seriously impacts those with existing diseases.  Sources: fct_city_daily; CPCB National Air Quality Index Bullet
- **D20** On which date in 2018 did Lucknow record its highest daily average AQI?  
  gold: `2018-05-14`  
  agent: Lucknow recorded its highest daily average AQI in 2018 on May 14, with an average AQI of 468.37 categorized as Severe. According to CPCB guidelines, a Severe AQI level affects healthy people and seriously impacts those with existing respiratory or cardiovascular diseases.   Sources: fct_city_daily; 
- **D21** On which date in 2019 did Patna record its highest daily average AQI?  
  gold: `2019-01-01`  
  agent: In 2019, Patna recorded its highest daily average AQI of 499 on January 1, placing it in the "Severe" category. According to CPCB guidelines, a Severe AQI (401–500) affects healthy people and seriously impacts those with existing diseases.   Sources: fct_city_daily; CPCB National Air Quality Index B
- **D23** Which monitoring station has the lowest PM2.5 data coverage?  
  gold: `DL011`  
  agent: The monitoring station with the lowest PM2.5 data coverage is East Arjun Nagar, Delhi - CPCB, with a PM2.5 data coverage percentage of 0.0%. Low or absent data coverage at individual stations can limit the ability to assess localized pollution trends and health risks such as those associated with fi
- **X04** Which AQI category did Muzaffarnagar fall into on 1 November 2025?  
  gold: `['Very Poor']`  
  agent: The available air quality data covers only January 2015 to July 2020, so data for November 1, 2025 is not present in the database.   Sources: Table `fct_city_daily` (no documents used).
- **X05** What was the prominent pollutant in Baddi on 1 November 2025?  
  gold: `['O3|ozone']`  
  agent: The available data only covers January 2015 to July 2020, so information for November 1, 2025, is not available.   Sources: fct_city_daily table.
- **X11** Between 1 and 26 January 2024, on how many days was Delhi's AQI in the Severe category?  
  gold: `['3 days|three days|3 of']`  
  agent: The available data covers the period from January 2015 to July 2020 only, so data for January 2024 is not available in the database.   Sources: fct_city_daily
- **X12** Between 1 and 26 January 2024, on how many days was Delhi's air quality Very Poor?  
  gold: `['22']`  
  agent: The dataset covers air quality data from January 2015 to July 2020 only, so data for January 2024 is not available in the database.   Sources: fct_city_daily
- **X13** What was Delhi's AQI on 26 January 2025 according to CPCB?  
  gold: `['216']`  
  agent: On 26 January 2025, Delhi's air quality was in the "Poor" category, with station-specific AQI values reaching 288 at Bawana, 276 at Wazirpur, and 264 at Jahangirpuri due to PM2.5 as the prominent pollutant. According to CPCB records, between 1 and 26 January 2025, Delhi experienced 11 Poor days and 

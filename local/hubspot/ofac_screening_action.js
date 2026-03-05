/**
 * HubSpot Custom Code Action — OFAC Sanctions Screening
 *
 * Workflow setup:
 *   1. Add a "Custom Code" action to your contact or company workflow.
 *   2. Paste this code into the action editor.
 *   3. Add secrets:
 *        OFAC_API_URL  – your Cloud Run URL (e.g. https://ofac-search-api-xxxxx.run.app)
 *        OFAC_API_KEY  – the API key from deploy output / Secret Manager
 *   4. Set input fields (Properties to include in code):
 *        firstname, lastname, company
 *   5. Map output fields to your HubSpot properties in subsequent workflow steps:
 *
 *   Output fields:
 *     ofac_check_status  – "Success" | "Fail" | "Skipped"
 *     ofac_check_result  – "Match"   | "No Match" | "Review"
 *     ofac_match_score   – raw score as string (e.g. "0.97")
 *     ofac_entity_uid    – OFAC entity ID of the best match
 *     ofac_matched_name  – the name that matched in the OFAC list
 *     ofac_entity_type   – "Individual" | "Entity" | "Vessel" | "Aircraft"
 *     ofac_programs      – sanctions programs (comma-separated)
 *     ofac_lists         – sanctions lists (comma-separated)
 *
 *   Dropdown options needed:
 *     OFAC Check Status:  Success, Fail, Skipped
 *     OFAC Check Result:  Match, No Match, Review
 */
const axios = require('axios');

exports.main = async (event, callback) => {
  const API_URL = process.env.OFAC_API_URL;
  const API_KEY = process.env.OFAC_API_KEY;

  const firstName = event.inputFields['firstname'] || '';
  const lastName  = event.inputFields['lastname']  || '';
  const company   = event.inputFields['company']   || '';

  // Screen company name if present, otherwise screen person name.
  const nameToScreen = company || `${firstName} ${lastName}`.trim();

  if (!nameToScreen) {
    callback({
      outputFields: {
        ofac_check_status:  'Skipped',
        ofac_check_result:  'No Match',
        ofac_match_score:   '0',
        ofac_entity_uid:    '',
        ofac_matched_name:  '',
        ofac_entity_type:   '',
        ofac_programs:      '',
        ofac_lists:         '',
      },
    });
    return;
  }

  try {
    const response = await axios.post(
      `${API_URL}/screen`,
      { name: nameToScreen },
      {
        headers: {
          'X-API-Key':    API_KEY,
          'Content-Type': 'application/json',
        },
        timeout: 18000,
      },
    );

    const { match_found, match_score, uid, matched_name, entity_type, programs, lists } = response.data;

    let ofac_check_result;
    if (!match_found)             ofac_check_result = 'No Match';
    else if (match_score >= 0.95) ofac_check_result = 'Match';
    else                          ofac_check_result = 'Review';

    callback({
      outputFields: {
        ofac_check_status:  'Success',
        ofac_check_result,
        ofac_match_score:   String(match_score),
        ofac_entity_uid:    uid || '',
        ofac_matched_name:  matched_name || '',
        ofac_entity_type:   entity_type || '',
        ofac_programs:      (programs || []).join(', '),
        ofac_lists:         (lists || []).join(', '),
      },
    });
  } catch (error) {
    console.error('OFAC screening error:', error.message);
    callback({
      outputFields: {
        ofac_check_status:  'Fail',
        ofac_check_result:  'No Match',
        ofac_match_score:   '0',
        ofac_entity_uid:    '',
        ofac_matched_name:  '',
        ofac_entity_type:   '',
        ofac_programs:      '',
        ofac_lists:         '',
      },
    });
  }
};

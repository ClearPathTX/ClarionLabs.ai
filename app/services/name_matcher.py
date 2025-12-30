"""
Smart Name Matching for Task Assignment
Uses fuzzy matching, nickname detection, and NLP patterns
"""
import re
from typing import List, Dict, Optional
from rapidfuzz import fuzz


class NameMatcher:
    """Smart name matching for task assignments"""

    COMMON_NICKNAMES = {
        'ben': ['benjamin', 'bennett'],
        'bob': ['robert'],
        'rob': ['robert'],
        'mike': ['michael'],
        'chris': ['christopher', 'christine', 'christina', 'christian'],
        'dave': ['david'],
        'dan': ['daniel', 'danielle'],
        'danny': ['daniel'],
        'matt': ['matthew'],
        'tom': ['thomas'],
        'will': ['william'],
        'bill': ['william'],
        'liz': ['elizabeth'],
        'beth': ['elizabeth'],
        'sam': ['samuel', 'samantha'],
        'alex': ['alexander', 'alexandra', 'alexis'],
        'andy': ['andrew'],
        'tony': ['anthony'],
        'joe': ['joseph'],
        'jim': ['james'],
        'jimmy': ['james'],
        'nick': ['nicholas'],
        'pat': ['patrick', 'patricia'],
        'rich': ['richard'],
        'rick': ['richard'],
        'steve': ['stephen', 'steven'],
        'tim': ['timothy'],
        'jake': ['jacob'],
    }

    # Reverse mapping: full name -> nicknames
    NICKNAME_TO_FULL = {}
    for nickname, full_names in COMMON_NICKNAMES.items():
        for full_name in full_names:
            if full_name not in NICKNAME_TO_FULL:
                NICKNAME_TO_FULL[full_name] = []
            NICKNAME_TO_FULL[full_name].append(nickname)

    @staticmethod
    def extract_names_from_text(text: str) -> List[str]:
        """Extract potential names from action item text using patterns"""
        names = []

        # Pattern 1: @mentions
        mentions = re.findall(r'@(\w+)', text)
        names.extend(mentions)

        # Pattern 2: "Name will/should/needs to..."
        will_pattern = re.findall(r'\b([A-Z][a-z]+)\s+(?:will|should|needs? to|can|must)\b', text)
        names.extend(will_pattern)

        # Pattern 3: "for Name"
        for_pattern = re.findall(r'\bfor\s+([A-Z][a-z]+)\b', text)
        names.extend(for_pattern)

        # Pattern 4: "Name's task/responsibility"
        possessive_pattern = re.findall(r'\b([A-Z][a-z]+)\'s\b', text)
        names.extend(possessive_pattern)

        # Pattern 5: "assign to Name" or "assigned to Name"
        assign_pattern = re.findall(r'\bassign(?:ed)?\s+to\s+([A-Z][a-z]+)\b', text)
        names.extend(assign_pattern)

        return [n.lower() for n in names if len(n) > 1]

    @staticmethod
    def check_nickname_match(candidate_name: str, text: str) -> bool:
        """Check if a nickname of the candidate appears in text"""
        candidate_lower = candidate_name.lower()
        text_lower = text.lower()

        # Check if any nickname for this person's name appears in text
        if candidate_lower in NameMatcher.NICKNAME_TO_FULL:
            nicknames = NameMatcher.NICKNAME_TO_FULL[candidate_lower]
            for nickname in nicknames:
                if nickname in text_lower:
                    return True

        # Check reverse: if candidate is a nickname, check for full names
        if candidate_lower in NameMatcher.COMMON_NICKNAMES:
            full_names = NameMatcher.COMMON_NICKNAMES[candidate_lower]
            for full_name in full_names:
                if full_name in text_lower:
                    return True

        return False

    @staticmethod
    def extract_initials(full_name: str) -> str:
        """Extract initials from full name (e.g., 'Ben Castro' -> 'bc')"""
        parts = full_name.split()
        if len(parts) >= 2:
            return ''.join([part[0] for part in parts]).lower()
        return ''

    @staticmethod
    def match_score(user_full_name: str, user_email: str, action_item_text: str, assignee_name: Optional[str] = None) -> Dict[str, any]:
        """
        Calculate match confidence score (0-100) for a user against action item

        Args:
            user_full_name: Full name from user profile (e.g., "Ben Castro")
            user_email: User's email address
            action_item_text: The action item text to search in
            assignee_name: Optional assignee name from Fireflies (e.g., "Ben")

        Returns:
            Dict with 'score' (int 0-100), 'matched_text' (str), and 'confidence_reason' (str)
        """
        text_lower = action_item_text.lower()
        full_name_lower = user_full_name.lower()
        email_name = user_email.split('@')[0].lower()

        name_parts = user_full_name.split()
        first_name = name_parts[0].lower() if name_parts else ''
        last_name = name_parts[-1].lower() if len(name_parts) > 1 else ''

        # Track best match
        score = 0
        matched_text = ''
        reason = ''

        # 1. Exact full name match (100 points) - highest confidence
        if full_name_lower in text_lower:
            return {
                'score': 100,
                'matched_text': user_full_name,
                'confidence_reason': 'Exact full name match'
            }

        # 2. Check assignee_name from Fireflies (90 points)
        if assignee_name:
            assignee_lower = assignee_name.lower()

            # Exact match with assignee_name
            if assignee_lower == full_name_lower:
                return {
                    'score': 95,
                    'matched_text': assignee_name,
                    'confidence_reason': 'Exact match with Fireflies assignee'
                }

            # First name matches assignee
            if first_name and assignee_lower == first_name:
                score = max(score, 90)
                matched_text = assignee_name
                reason = 'First name matches Fireflies assignee'

            # Fuzzy match with assignee
            assignee_fuzzy = fuzz.ratio(full_name_lower, assignee_lower)
            if assignee_fuzzy >= 80:
                score = max(score, 85)
                matched_text = assignee_name
                reason = f'Fuzzy match with Fireflies assignee ({assignee_fuzzy}%)'

        # 3. Exact first name match in text (80 points)
        if first_name and first_name in text_lower:
            if score < 80:
                score = 80
                matched_text = first_name
                reason = 'First name found in text'

        # 4. Exact last name match in text (75 points)
        if last_name and last_name in text_lower:
            if score < 75:
                score = 75
                matched_text = last_name
                reason = 'Last name found in text'

        # 5. Nickname match (70 points)
        if NameMatcher.check_nickname_match(first_name, text_lower):
            if score < 70:
                score = 70
                matched_text = first_name + ' (nickname)'
                reason = 'Nickname match found'

        # 6. Email username match (65 points)
        if email_name in text_lower:
            if score < 65:
                score = 65
                matched_text = email_name
                reason = 'Email username match'

        # 7. Initials match (e.g., "BC" for "Ben Castro") (60 points)
        initials = NameMatcher.extract_initials(user_full_name)
        if initials and len(initials) >= 2:
            # Check for initials as standalone (e.g., "BC", "B.C.", "b.c.")
            initials_patterns = [
                initials,  # bc
                '.'.join(initials),  # b.c.
                ' '.join(initials),  # b c
            ]
            for pattern in initials_patterns:
                if pattern in text_lower:
                    if score < 60:
                        score = 60
                        matched_text = initials.upper()
                        reason = 'Initials match'
                    break

        # 8. Extracted name patterns (using NLP) (65-75 points depending on confidence)
        extracted_names = NameMatcher.extract_names_from_text(action_item_text)
        for extracted_name in extracted_names:
            # Exact match with first name
            if first_name and extracted_name == first_name:
                if score < 75:
                    score = 75
                    matched_text = extracted_name
                    reason = 'Name extracted from action pattern'

            # Fuzzy match with full name
            fuzzy_score = fuzz.ratio(full_name_lower, extracted_name)
            if fuzzy_score >= 75:
                if score < 70:
                    score = 70
                    matched_text = extracted_name
                    reason = f'Fuzzy match with extracted name ({fuzzy_score}%)'

            # Fuzzy match with first name
            if first_name:
                first_fuzzy = fuzz.ratio(first_name, extracted_name)
                if first_fuzzy >= 80:
                    if score < 65:
                        score = 65
                        matched_text = extracted_name
                        reason = f'Fuzzy first name match ({first_fuzzy}%)'

        return {
            'score': score,
            'matched_text': matched_text,
            'confidence_reason': reason
        }

    @staticmethod
    def find_best_match(users: List[dict], action_item: Dict) -> Optional[Dict]:
        """
        Find the best matching user for an action item

        Args:
            users: List of user dicts with 'id', 'full_name', 'email'
            action_item: Dict with 'text' and optional 'assignee_name'

        Returns:
            Dict with 'user_id', 'score', 'matched_text', 'confidence_reason' or None
        """
        text = action_item.get('text', '')
        assignee_name = action_item.get('assignee_name')

        best_match = None
        best_score = 0

        for user in users:
            match_result = NameMatcher.match_score(
                user_full_name=user.get('full_name', ''),
                user_email=user.get('email', ''),
                action_item_text=text,
                assignee_name=assignee_name
            )

            if match_result['score'] > best_score:
                best_score = match_result['score']
                best_match = {
                    'user_id': user['id'],
                    **match_result
                }

        # Only return if score meets minimum threshold
        if best_match and best_match['score'] >= 60:
            return best_match

        return None

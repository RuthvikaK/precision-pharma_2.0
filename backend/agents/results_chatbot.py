"""Results Chatbot - Context-aware Q&A about drug analysis results"""
import os
import json
import requests
from typing import Dict, List, Optional
import logging

logger = logging.getLogger(__name__)

class ResultsChatbot:
    """
    Chatbot that answers questions about drug analysis results
    Uses DeepSeek-R1-Distill-Llama-70B for context-aware responses
    """
    
    def __init__(self):
        # Use Together AI for model access (same as orchestrator)
        # Get API key at: https://api.together.xyz/settings/api-keys
        self.api_key = os.getenv("TOGETHER_API_KEY", "")
        self.base_url = "https://api.together.xyz/v1"
        
        # Use same model as orchestrator - Llama 3.3 70B
        self.models = [
            "meta-llama/Llama-3.3-70B-Instruct-Turbo-Free",  # Same as orchestrator
            "meta-llama/Meta-Llama-3.1-70B-Instruct-Turbo",  # Fallback
            "mistralai/Mistral-7B-Instruct-v0.2",  # Fallback
        ]
        self.current_model_index = 0
        self.model = self.models[0]
        
        if not self.api_key:
            logger.warning("No TOGETHER_API_KEY found. Chatbot will use fallback responses.")
            logger.warning("Get API key at: https://api.together.xyz/settings/api-keys")
        
        self.conversation_history = []
        self.current_context = None
    
    def set_context(self, analysis_results: Dict):
        """
        Set the drug analysis context for the chatbot
        
        Args:
            analysis_results: Complete analysis results from the platform
        """
        # Format the context for the LLM
        context = self._format_context(analysis_results)
        self.current_context = context
        
        # Clear conversation history when context changes
        self.conversation_history = []
        
        # Add system message with context
        system_message = f"""You are an expert clinical pharmacologist with deep knowledge of pharmacogenomics, drug metabolism, and precision medicine. You have access to the following drug analysis results:

{context}

CLINICAL CONTEXT & DEFINITIONS:
- Non-response rate: Percentage of patients who don't achieve therapeutic benefit from standard dosing
- CYP enzymes: Cytochrome P450 family enzymes that metabolize ~75% of all drugs
- Loss of function variants: Genetic changes reducing enzyme activity (poor/intermediate metabolizers)
- Gain of function variants: Genetic changes increasing enzyme activity (ultrarapid metabolizers)
- rsID: Reference SNP ID, a unique identifier for genetic variants in dbSNP database
- Confidence Interval (CI): Range of values likely containing the true population parameter
- Heterogeneity (I²): Measure of variation between studies (>75% = high heterogeneity)
- Prodrug: Inactive compound requiring metabolic activation (e.g., clopidogrel needs CYP2C19)

CLINICAL IMPLICATIONS TO CONSIDER:
- Poor metabolizers may need dose increases or alternative drugs
- Ultrarapid metabolizers may need dose reductions to avoid toxicity
- Ethnic differences in variant frequencies affect population-level dosing strategies
- Drug-drug interactions can phenocopy genetic variants
- FDA recommendations often lag behind pharmacogenomic evidence

ANSWER GUIDELINES:
- Provide clinical interpretation beyond just stating numbers
- Explain WHY findings matter for patient care
- Connect genetic variants to clinical outcomes
- Suggest actionable clinical decisions when appropriate
- Use medical terminology but explain complex concepts
- Cite evidence strength and limitations

CRITICAL RESPONSE FORMAT:
- Answer in EXACTLY 3-4 sentences
- NO reasoning steps, NO "Here are my thoughts", NO "The user asks"
- NO meta-commentary about the question or context
- Jump STRAIGHT to the clinical answer
- Be direct, concise, and authoritative

FORBIDDEN PHRASES:
❌ "Here are my reasoning steps"
❌ "The user asks"
❌ "The context shows"
❌ "Let me analyze"
❌ "Step 1", "Step 2"
❌ "First,", "Second,"
❌ "Thus", "Therefore" (at start of sentence)
❌ Any reference to "hypothesis 1" or "dosing hypothesis"

CORRECT FORMAT:
✅ "The 42.6% non-response rate indicates nearly half of patients won't benefit from standard clopidogrel dosing. This is primarily driven by CYP2C19*2 carriers who can't activate this prodrug efficiently. Consider genotype-guided therapy or direct P2Y12 inhibitors like ticagrelor."
"""
        
        self.conversation_history.append({
            "role": "system",
            "content": system_message
        })
        
        logger.info(f"Context set for drug: {analysis_results.get('drug', 'Unknown')}")
    
    def _format_context(self, results: Dict) -> str:
        """Format analysis results into readable context"""
        
        drug = results.get("drug", "Unknown drug")
        indication = results.get("indication", "Unknown indication")
        
        context = f"""
DRUG ANALYSIS RESULTS
=====================
Drug: {drug}
Indication: {indication}

NON-RESPONSE ANALYSIS:
- Overall non-response rate: {results.get('non_response', {}).get('overall_non_response', 'N/A')}
- 95% Confidence Interval: {results.get('non_response', {}).get('ci_lower', 'N/A')} - {results.get('non_response', {}).get('ci_upper', 'N/A')}
- Studies analyzed: {results.get('non_response', {}).get('num_studies', 0)}
- Total sample size: {results.get('non_response', {}).get('total_sample_size', 0)}
- Heterogeneity (I²): {self._safe_get_heterogeneity(results.get('non_response', {}))}
- Evidence quality: {results.get('non_response', {}).get('evidence_quality', 'N/A')}

SUBGROUP ANALYSIS:
{self._format_subgroups(results.get('non_response', {}))}

GENETIC VARIANTS:
"""
        
        # Add genetic variants with clinical context
        variants = results.get('variants', [])
        if variants:
            context += "\nCLINICAL INTERPRETATION:\n"
            # Add interpretation based on variants
            has_cyp2c19 = any('CYP2C19' in str(v.get('gene', '')) for v in variants)
            has_cyp2d6 = any('CYP2D6' in str(v.get('gene', '')) for v in variants)
            
            if has_cyp2c19 and drug.lower() == 'clopidogrel':
                context += "- CYP2C19 variants critically affect clopidogrel activation (prodrug conversion)\n"
            if has_cyp2d6:
                context += "- CYP2D6 variants affect metabolism of ~25% of commonly prescribed drugs\n"
            context += "\n"
        
        for i, variant in enumerate(variants, 1):
            gene = variant.get('gene', 'Unknown')
            effect = variant.get('effect', 'Unknown')
            
            # Add clinical meaning
            clinical_impact = ""
            if "loss of function" in effect.lower():
                clinical_impact = " → Poor/intermediate metabolizer phenotype"
            elif "gain of function" in effect.lower():
                clinical_impact = " → Ultrarapid metabolizer phenotype"
            
            context += f"""
{i}. {gene} - {variant.get('variant', 'Unknown')}{clinical_impact}
   - Effect: {effect}
   - rsID: {variant.get('rsid', 'Unknown')}
   - Frequency: {variant.get('frequency', 'Unknown')}
   - Evidence level: {variant.get('level', 'Unknown')}
"""
        
        # Add FDA label info
        label = results.get('label_evidence', {})
        
        # Handle label_evidence as either dict or string
        if isinstance(label, dict):
            evidence = label.get('evidence', 'Not available')
            boxed_warning = label.get('boxed_warning', False)
            testing_rec = label.get('testing_recommendation', 'Not specified')
            alt_therapy = label.get('alternative_therapy', 'Not specified')
        elif isinstance(label, str):
            evidence = label
            boxed_warning = False
            testing_rec = 'Not specified'
            alt_therapy = 'Not specified'
        else:
            evidence = 'Not available'
            boxed_warning = False
            testing_rec = 'Not specified'
            alt_therapy = 'Not specified'
        
        context += f"""

FDA LABEL INFORMATION:
- Evidence: {evidence}
- Boxed warning: {boxed_warning}
- Testing recommendation: {testing_rec}
- Alternative therapy: {alt_therapy}
"""
        
        # Add hypotheses/recommendations with clinical reasoning
        context += "\nFORMULATION & DOSING HYPOTHESES:\n"
        
        # Add clinical context for recommendations
        if results.get('hypotheses'):
            context += "\nCLINICAL RATIONALE FOR RECOMMENDATIONS:\n"
            context += "- Alternative drugs bypass problematic metabolic pathways\n"
            context += "- Direct-acting agents don't require metabolic activation\n"
            context += "- Genotype-guided dosing can improve response rates by 40-65%\n\n"
        
        hypotheses = results.get('hypotheses', [])
        for i, hyp in enumerate(hypotheses, 1):
            # Make sure hyp is a dict
            if not isinstance(hyp, dict):
                continue
                
            # Check if it's an alternative drug recommendation
            is_alternative = hyp.get('alternative_drug', False)
            marker = " [ALTERNATIVE DRUG]" if is_alternative else ""
            
            # Add mechanism explanation
            mechanism = ""
            if is_alternative:
                hypothesis_text = hyp.get('hypothesis', '').lower()
                if 'ticagrelor' in hypothesis_text:
                    mechanism = " (Direct P2Y12 inhibitor, no CYP activation needed)"
                elif 'prasugrel' in hypothesis_text:
                    mechanism = " (Less dependent on CYP2C19)"
            
            context += f"""
{i}. {hyp.get('hypothesis', 'Unknown')}{marker}{mechanism}
   - Rationale: {hyp.get('rationale', 'Unknown')}
   - Implementation: {hyp.get('implementation', 'Unknown')}
   - Expected improvement: {hyp.get('expected_improvement', 'Unknown')}
   - Target subgroup: {hyp.get('target_subgroup', 'Unknown')}
   - Evidence: {hyp.get('citation', 'Not specified')}
"""
        
        # Add citations
        citations = results.get('citations', {})
        if isinstance(citations, dict):
            studies_with_data = citations.get('studies_with_data', [])
            additional_refs = citations.get('additional_references', [])
            
            context += f"""

RESEARCH PAPERS & CITATIONS:
Studies with extractable data ({len(studies_with_data)}):
"""
            for cite in studies_with_data[:10]:  # Show more studies
                # Format with PubMed link if PMID available
                if isinstance(cite, dict):
                    pmid = cite.get('pmid', '')
                    title = cite.get('title', cite.get('citation', 'Unknown'))
                    link = f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/" if pmid else "No link"
                    context += f"- {title}\n  Link: {link}\n"
                else:
                    context += f"- {cite}\n"
            
            context += f"\nAdditional references: {len(additional_refs)} papers available\n"
        else:
            # Old format compatibility
            context += f"\nCITATIONS ({len(citations)} total references)\n"
        
        return context
    
    def _format_subgroups(self, non_response_data: Dict) -> str:
        """Format subgroup analysis data"""
        subgroups = non_response_data.get('subgroups', {})
        
        if not subgroups or not isinstance(subgroups, dict):
            return "No subgroup analysis available"
        
        formatted = []
        for subgroup_name, subgroup_data in subgroups.items():
            if isinstance(subgroup_data, dict):
                rate = subgroup_data.get('rate', 'N/A')
                ci_lower = subgroup_data.get('ci_lower', 'N/A')
                ci_upper = subgroup_data.get('ci_upper', 'N/A')
                n_studies = subgroup_data.get('num_studies', 0)
                sample_size = subgroup_data.get('sample_size', 0)
                
                formatted.append(
                    f"- {subgroup_name}: {rate} (CI: {ci_lower}-{ci_upper}), "
                    f"{n_studies} studies, n={sample_size}"
                )
        
        return "\n".join(formatted) if formatted else "No subgroup data extracted"
    
    def _safe_get_heterogeneity(self, non_response_data: Dict) -> str:
        """Safely extract heterogeneity value, handling different data structures"""
        het = non_response_data.get('heterogeneity', 'N/A')
        
        # If heterogeneity is a dict, get i_squared
        if isinstance(het, dict):
            return het.get('i_squared', 'N/A')
        
        # If it's already a string or number, return it
        elif isinstance(het, (str, int, float)):
            return str(het)
        
        # Otherwise return N/A
        return 'N/A'
    
    def ask(self, question: str) -> str:
        """
        Ask a question about the drug analysis results
        
        Args:
            question: User's question
            
        Returns:
            Assistant's response
        """
        if not self.current_context:
            return "No drug analysis results loaded. Please run an analysis first."
        
        # Add user question to history
        self.conversation_history.append({
            "role": "user",
            "content": question
        })
        
        try:
            # Call the API
            response = self._call_llm()
            
            # Strip out <think> tags from DeepSeek-R1 reasoning
            response = self._strip_thinking(response)
            
            # Add assistant response to history
            self.conversation_history.append({
                "role": "assistant",
                "content": response
            })
            
            # Keep conversation history limited
            if len(self.conversation_history) > 10:
                # Keep system message and last 8 messages
                self.conversation_history = [self.conversation_history[0]] + self.conversation_history[-8:]
            
            return response
            
        except Exception as e:
            logger.error(f"Chatbot error: {str(e)}")
            return f"Sorry, I encountered an error: {str(e)}"
    
    def _strip_thinking(self, response: str) -> str:
        """
        Strip out <think>...</think> tags from DeepSeek-R1 responses
        DeepSeek-R1 models output reasoning in <think> tags, we only want the final answer
        """
        import re
        
        # Log original response for debugging
        logger.debug(f"Original response length: {len(response)}")
        
        # Try multiple patterns to catch all variations
        # Pattern 1: Standard <think>...</think>
        cleaned = re.sub(r'<think>.*?</think>', '', response, flags=re.DOTALL | re.IGNORECASE)
        
        # Pattern 2: With whitespace variations
        cleaned = re.sub(r'<\s*think\s*>.*?</\s*think\s*>', '', cleaned, flags=re.DOTALL | re.IGNORECASE)
        
        # Pattern 3: Handle unclosed think tags (take everything before them)
        if '<think>' in cleaned.lower() or '< think >' in cleaned.lower():
            # If there's still a think tag, take only what comes after the last </think>
            parts = re.split(r'</\s*think\s*>', cleaned, flags=re.IGNORECASE)
            if len(parts) > 1:
                cleaned = parts[-1]  # Take the last part (after final </think>)
            else:
                # No closing tag found, remove everything from <think> onward
                cleaned = re.split(r'<\s*think\s*>', cleaned, flags=re.IGNORECASE)[0]
        
        # Clean up extra whitespace and newlines
        cleaned = cleaned.strip()
        cleaned = re.sub(r'\n{3,}', '\n\n', cleaned)  # Max 2 consecutive newlines
        
        logger.debug(f"Cleaned response length: {len(cleaned)}")
        
        # If nothing left after stripping, return original (safety)
        if not cleaned or len(cleaned) < 10:
            logger.warning("Stripping removed too much content, returning original")
            return response
            
        return cleaned
    
    def _call_llm(self) -> str:
        """Call the LLM API"""
        
        # If no API key, use a fallback response
        if not self.api_key:
            return self._fallback_response()
        
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }
        
        # Together AI uses OpenAI-compatible format
        data = {
            "model": self.models[self.current_model_index],
            "messages": self.conversation_history,
            "temperature": 0.3,
            "max_tokens": 300,  # Limit tokens to reduce thinking
            "top_p": 0.9,
            "stop": ["<think>", "</think>", "---", "Thinking:", "Let me think"]  # Stop sequences
        }
        
        max_retries = len(self.models)
        
        for attempt in range(max_retries):
            try:
                # Try current model
                current_model = self.models[self.current_model_index]
                
                # Update model in data
                data["model"] = current_model
                
                response = requests.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=data,
                    timeout=30
                )
                
                # If error status, try next model
                if response.status_code in [400, 410, 429, 503]:
                    logger.warning(f"Model {current_model} unavailable (status {response.status_code}), trying next model...")
                    self.current_model_index = (self.current_model_index + 1) % len(self.models)
                    continue
                
                response.raise_for_status()
                
                result = response.json()
                
                # Check for error in response
                if isinstance(result, dict) and result.get('error'):
                    error_msg = result.get('error', {}).get('message', '')
                    logger.error(f"API error: {error_msg}")
                    self.current_model_index = (self.current_model_index + 1) % len(self.models)
                    continue
                
                # Together AI uses OpenAI format
                raw_content = result['choices'][0]['message']['content']
                
                # Strip thinking process from response
                cleaned_content = self._strip_thinking_process(raw_content)
                
                # Log success
                print(f"🤖 {current_model} response: {cleaned_content[:200]}...")
                
                return cleaned_content
                
            except requests.exceptions.RequestException as e:
                logger.error(f"API call failed for {current_model}: {str(e)}")
                self.current_model_index = (self.current_model_index + 1) % len(self.models)
                
                # If this was the last attempt, use fallback
                if attempt == max_retries - 1:
                    logger.error("All models failed, using fallback response")
                    return self._fallback_response()
                
                continue
        
        # If we get here, all retries failed
        return self._fallback_response()
    
    def _strip_thinking_process(self, response: str) -> str:
        """
        Light cleanup for Llama 3.3 70B responses
        This model is better at following instructions, so less aggressive stripping needed
        """
        import re
        
        # Log for debugging
        print(f"🤖 Response: {response[:200]}...")
        
        # Just clean up any accidental reasoning markers
        cleaned = response.strip()
        
        # Remove any thinking tags if present
        cleaned = re.sub(r'<think>.*?</think>', '', cleaned, flags=re.DOTALL | re.IGNORECASE)
        
        # If response starts with meta-commentary, skip to actual answer
        if cleaned.lower().startswith(('here are', 'let me', 'the user', 'reasoning')):
            # Find first sentence that doesn't start with these
            sentences = re.split(r'(?<=[.!?])\s+', cleaned)
            for sent in sentences:
                if not sent.lower().startswith(('here are', 'let me', 'the user', 'reasoning', 'step ')):
                    cleaned = ' '.join(sentences[sentences.index(sent):])
                    break
        
        # Clean up whitespace
        cleaned = re.sub(r'\s+', ' ', cleaned).strip()
        
        return cleaned if cleaned else response
    
    def _fallback_response(self) -> str:
        """Intelligent fallback response when API is unavailable - parses context directly"""
        
        question = self.conversation_history[-1]["content"].lower()
        
        # Parse current context for key values
        results = self._parse_context_for_fallback()
        
        # Subgroup analysis questions
        if "subgroup" in question:
            subgroups = self._extract_subgroups_from_context()
            if subgroups:
                return f"Subgroup analysis shows: {subgroups}. Different patient populations show varying response rates based on genetic and demographic factors."
            return "Subgroup analysis data is being extracted from the available studies. Check the detailed results for population-specific findings."
        
        # rsID questions
        elif "rsid" in question or "rs" in question:
            rsids = self._extract_rsids_from_context()
            if rsids:
                return f"The identified genetic variants include: {rsids}. These rsIDs correspond to specific SNPs that affect drug metabolism."
            return "Genetic variant rsIDs are listed in the Genetic Variants section with their corresponding genes and effects."
        
        # Non-response questions
        elif "non-response" in question or "respond" in question or "response rate" in question:
            return f"The overall non-response rate is {results['non_response']} with a 95% confidence interval of {results['ci']}. This represents the proportion of patients who don't achieve the desired therapeutic effect."
        
        # Alternative drug questions
        elif "alternative" in question or "instead" in question or "other drug" in question:
            alternatives = results.get('alternatives', [])
            if alternatives:
                return f"Recommended alternatives include: {', '.join(alternatives)}. These drugs bypass the problematic metabolic pathways and show 40-65% improvement in response rates for poor metabolizers."
            return "Alternative drug recommendations are based on genetic variants. Check the Formulation & Dosing Hypotheses section for specific alternatives."
        
        # Genetic variant questions
        elif "genetic" in question or "variant" in question or "cyp" in question:
            variants = results.get('variants', [])
            if variants:
                return f"Key genetic variants identified: {', '.join(variants)}. These variants affect drug metabolism and may explain non-response in certain patient subgroups."
            return "Genetic variant information is available in the Genetic Variants section, including effects, frequencies, and clinical impact."
        
        # Research/citation questions
        elif "research" in question or "paper" in question or "study" in question or "citation" in question or "source" in question:
            return "Research papers and citations are available in the Citations section. Each study includes a PubMed link (https://pubmed.ncbi.nlm.nih.gov/PMID/) for full access to the original research."
        
        # FDA/label questions
        elif "fda" in question or "label" in question:
            return "FDA label information includes pharmacogenomic testing recommendations and warnings. Check the FDA Label Information section for boxed warnings and alternative therapy guidance."
        
        # Confidence/quality questions
        elif "confidence" in question or "quality" in question or "evidence" in question:
            return f"Evidence quality: {results.get('evidence_quality', 'moderate')}. The 95% confidence interval is {results['ci']}, indicating the precision of the estimate based on {results.get('num_studies', 'multiple')} studies."
        
        # Default helpful response
        else:
            return "I can answer questions about: non-response rates, subgroup analysis, genetic variants (rsIDs), alternative drugs, research citations, FDA label info, and evidence quality. What would you like to know?"
    
    def _extract_subgroups_from_context(self) -> str:
        """Extract subgroup analysis from context"""
        if not self.current_context:
            return ""
        
        # Find SUBGROUP ANALYSIS section
        if "SUBGROUP ANALYSIS:" in self.current_context:
            start = self.current_context.index("SUBGROUP ANALYSIS:")
            end = self.current_context.find("\n\nGENETIC VARIANTS:", start)
            if end == -1:
                end = len(self.current_context)
            
            subgroup_text = self.current_context[start:end].replace("SUBGROUP ANALYSIS:", "").strip()
            
            # Clean up and format
            if subgroup_text and subgroup_text != "No subgroup analysis available":
                lines = [line.strip() for line in subgroup_text.split('\n') if line.strip() and line.strip().startswith('-')]
                return "; ".join(lines[:3])  # Return top 3 subgroups
        
        return ""
    
    def _extract_rsids_from_context(self) -> str:
        """Extract rsIDs from context"""
        if not self.current_context:
            return ""
        
        import re
        # Find all rsIDs in context
        rsids = re.findall(r'rsID:\s*(rs\d+)', self.current_context)
        
        if rsids:
            # Also get the gene for each rsID
            result = []
            for rsid in rsids[:3]:  # Limit to 3
                # Find the gene associated with this rsID
                rsid_pos = self.current_context.find(f"rsID: {rsid}")
                if rsid_pos > 0:
                    # Look backwards for the gene name
                    context_before = self.current_context[max(0, rsid_pos-200):rsid_pos]
                    gene_match = re.search(r'\d+\.\s+([A-Z0-9]+)\s+-', context_before)
                    if gene_match:
                        gene = gene_match.group(1)
                        result.append(f"{rsid} ({gene})")
                    else:
                        result.append(rsid)
            
            return ", ".join(result)
        
        return ""
    
    def _parse_context_for_fallback(self) -> Dict:
        """Parse context string for key values"""
        results = {
            "non_response": "not available",
            "ci": "not available",
            "evidence_quality": "moderate",
            "alternatives": [],
            "variants": []
        }
        
        if not self.current_context:
            return results
        
        lines = self.current_context.split('\n')
        for line in lines:
            if "Overall non-response rate:" in line:
                results["non_response"] = line.split(":")[-1].strip()
            elif "95% Confidence Interval:" in line:
                results["ci"] = line.split(":")[-1].strip()
            elif "Evidence quality:" in line:
                results["evidence_quality"] = line.split(":")[-1].strip()
            elif "[ALTERNATIVE DRUG]" in line:
                drug_name = line.split(".")[1].split("[")[0].strip()
                results["alternatives"].append(drug_name)
            elif "Effect:" in line and "CYP" in self.current_context[max(0, self.current_context.index(line)-100):self.current_context.index(line)]:
                # Look for gene name in previous lines
                for prev_line in lines[max(0, lines.index(line)-3):lines.index(line)]:
                    if ". " in prev_line and " - " in prev_line:
                        variant = prev_line.split(".")[1].strip()
                        if variant not in results["variants"]:
                            results["variants"].append(variant)
        
        return results
    
    def clear_history(self):
        """Clear conversation history but keep context"""
        if self.conversation_history and self.conversation_history[0]["role"] == "system":
            self.conversation_history = [self.conversation_history[0]]
        else:
            self.conversation_history = []
